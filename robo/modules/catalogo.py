import csv
import logging
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config import settings

logger = logging.getLogger(__name__)

COLUNAS = ["sku", "nome", "fornecedor", "preco", "em_promocao"]


def criar_sessao():
    sessao = requests.Session()
    sessao.headers.update({
        "User-Agent": f"ContaFacilBot/1.0 (RA {settings.RA})"
    })
    return sessao


def verificar_robots(sessao, url):
    robots_url = urljoin(url, "/robots.txt")
    parser = RobotFileParser()
    parser.set_url(robots_url)

    resposta = sessao.get(
        robots_url,
        timeout=settings.TIMEOUT_SEGUNDOS
    )
    resposta.raise_for_status()
    parser.parse(resposta.text.splitlines())

    agente = f"ContaFacilBot/1.0 (RA {settings.RA})"

    if not parser.can_fetch(agente, url):
        raise PermissionError("O robots.txt não permite acessar o catálogo.")

    atraso = parser.crawl_delay(agente)
    if atraso is None:
        atraso = parser.crawl_delay("*")

    return max(0, int(atraso or 0))


def primeiro_texto(elemento, seletores):
    for seletor in seletores:
        encontrado = elemento.select_one(seletor)
        if encontrado:
            texto = encontrado.get_text(" ", strip=True)
            if texto:
                return texto
    return ""


def extrair_produto(card):
    sku = (
        card.get("data-sku")
        or card.get("data-id")
        or card.get("data-product-id")
        or ""
    )

    if not sku:
        sku = primeiro_texto(card, [
            ".sku", ".produto-sku", "[class*='sku']",
            "[data-testid='sku']"
        ])

    nome = primeiro_texto(card, [
        ".nome", ".produto-nome", ".product-name",
        ".product-title", "h2", "h3", "h4",
        "[class*='nome']", "[class*='title']"
    ])

    fornecedor = primeiro_texto(card, [
        ".fornecedor", ".supplier", "[class*='fornecedor']",
        "[class*='supplier']"
    ])

    preco_promocional = primeiro_texto(card, [
        ".preco-promocional", ".preco-promo",
        ".price-sale", ".sale-price", "[class*='promo']"
    ])

    preco_normal = primeiro_texto(card, [
        ".preco", ".price", ".valor",
        "[class*='preco']", "[class*='price']"
    ])

    em_promocao = bool(preco_promocional)

    preco = preco_promocional or preco_normal

    if not sku:
        texto = card.get_text(" ", strip=True)
        encontrado = re.search(r"\bSKU\s*[:#-]?\s*([A-Z0-9_-]+)", texto, re.I)
        if encontrado:
            sku = encontrado.group(1)

    if not preco:
        texto = card.get_text(" ", strip=True)
        encontrado = re.search(
            r"(?:R\$|BRL)\s*[\d.,]+",
            texto,
            re.I
        )
        if encontrado:
            preco = encontrado.group(0)

    preco = re.sub(r"\s+", " ", preco).strip()

    if not all((sku, nome, fornecedor, preco)):
        return None

    return {
        "sku": str(sku).strip(),
        "nome": nome,
        "fornecedor": fornecedor,
        "preco": preco,
        "em_promocao": "sim" if em_promocao else "nao"
    }


def localizar_cards(soup):
    seletores = [
        ".produto",
        ".product-card",
        ".produto-card",
        ".card-produto",
        "[data-sku]",
        "article"
    ]

    for seletor in seletores:
        cards = soup.select(seletor)
        validos = []

        for card in cards:
            produto = extrair_produto(card)
            if produto:
                validos.append(produto)

        if validos:
            return validos

    return []


def localizar_proxima_pagina(soup, url_atual):
    seletores = [
        "a[rel='next']",
        ".pagination a.next",
        ".paginacao a.proxima",
        "a.proxima",
        "a.next",
        "a[aria-label*='Próxima']",
        "a[aria-label*='Next']"
    ]

    for seletor in seletores:
        link = soup.select_one(seletor)
        if link and link.get("href"):
            return urljoin(url_atual, link["href"])

    for link in soup.find_all("a", href=True):
        texto = link.get_text(" ", strip=True).lower()
        if texto in ("próxima", "proxima", "next", ">", "»"):
            return urljoin(url_atual, link["href"])

    return ""


def salvar_catalogo(produtos):
    pasta = Path(settings.SAIDA_DIR)
    pasta.mkdir(parents=True, exist_ok=True)

    caminho = pasta / "catalogo.csv"
    produtos = sorted(produtos, key=lambda item: item["sku"])

    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=COLUNAS
        )
        escritor.writeheader()
        escritor.writerows(produtos)

    return caminho


def executar_catalogo():
    sessao = criar_sessao()
    produtos_por_sku = {}
    visitadas = set()

    try:
        url = settings.CATALOGO_URL
        atraso = verificar_robots(sessao, url)

        while url and url not in visitadas:
            visitadas.add(url)

            resposta = sessao.get(
                url,
                timeout=settings.TIMEOUT_SEGUNDOS
            )
            resposta.raise_for_status()

            if resposta.status_code != 200:
                raise requests.HTTPError(
                    f"Resposta inesperada: HTTP {resposta.status_code}"
                )

            soup = BeautifulSoup(resposta.text, "html.parser")

            produtos = localizar_cards(soup)

            for produto in produtos:
                produtos_por_sku[produto["sku"]] = produto

            logger.info(
                "Página do catálogo processada: %s produto(s)",
                len(produtos)
            )

            proxima = localizar_proxima_pagina(soup, url)

            if not proxima:
                break

            if urlparse(proxima).netloc != urlparse(settings.CATALOGO_URL).netloc:
                logger.warning("Paginação externa ignorada")
                break

            if atraso:
                time.sleep(atraso)

            url = proxima

        lista = list(produtos_por_sku.values())
        caminho = salvar_catalogo(lista)

        logger.info("Catálogo concluído: %s produtos", len(lista))

        return {
            "produtos": lista,
            "arquivo": str(caminho)
        }

    except Exception:
        logger.exception("Erro ao consultar o catálogo")
        return {
            "produtos": [],
            "erro": "Falha ao consultar o catálogo"
        }

    finally:
        sessao.close()
