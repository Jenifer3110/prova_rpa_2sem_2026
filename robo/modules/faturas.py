import asyncio
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from openpyxl import Workbook
from pypdf import PdfReader

from config import settings

logger = logging.getLogger(__name__)

COLUNAS_FATURAS = [
    "arquivo", "numero", "documento", "razao_social", "categoria",
    "emissao", "vencimento", "moeda", "valor_original",
    "cotacao", "valor_brl", "email_contato"
]

COLUNAS_PENDENCIAS = ["arquivo", "motivo"]
COLUNAS_RESUMO = ["razao_social", "qtd_faturas", "total_brl"]
COLUNAS_ANOMALIAS = ["arquivo", "tipo", "detalhe"]


def digitos(valor):
    return re.sub(r"\D", "", str(valor or ""))


def mascarar_email(email):
    if not email or "@" not in str(email):
        return ""
    usuario, dominio = str(email).split("@", 1)
    return (usuario[:1] + "***@" + dominio) if usuario else "***@" + dominio


def decimal_valor(valor):
    texto = str(valor or "").strip()
    texto = texto.replace("R$", "").replace("USD", "").replace("EUR", "")
    texto = texto.replace("BRL", "").replace(" ", "")
    texto = re.sub(r"[^\d,.\-]", "", texto)

    if not texto or texto in {".", ",", "-"}:
        raise ValueError("Valor ausente ou inválido")

    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(".", "").replace(",", ".")

    try:
        resultado = Decimal(texto)
    except InvalidOperation:
        raise ValueError("Valor monetário inválido")

    if not resultado.is_finite() or resultado <= 0:
        raise ValueError("Valor monetário deve ser maior que zero")

    return resultado.quantize(Decimal("0.01"))


def normalizar_data(valor):
    texto = str(valor or "").strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto, formato).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return ""


def carregar_fornecedores():
    caminho = Path(settings.DADOS_DIR) / "fornecedores.xlsx"
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")

    import pandas as pd

    planilha = pd.read_excel(caminho, dtype=str)
    resultado = {}

    for _, linha in planilha.iterrows():
        documento = digitos(linha.get("documento", ""))
        if not documento:
            continue

        resultado[documento] = {
            "razao_social": str(linha.get("razao_social", "") or "").strip(),
            "categoria": str(linha.get("categoria", "") or "").strip(),
            "email": str(linha.get("email", "") or "").strip(),
            "moeda": str(linha.get("moeda", "BRL") or "BRL").strip().upper()
        }

    return resultado


def extrair_texto_pdf(caminho):
    leitor = PdfReader(str(caminho))
    partes = []

    for pagina in leitor.pages:
        partes.append(pagina.extract_text() or "")

    texto = "\n".join(partes).strip()
    if not texto:
        raise ValueError("PDF sem texto extraível")

    return texto


def localizar_documento(texto):
    padroes = [
        r"CNPJ\s*[:\-]?\s*([0-9./\-\s]{14,25})",
        r"Tax\s*ID\s*[:\-]?\s*([0-9.\-\s]{9,20})",
        r"Documento\s*[:\-]?\s*([0-9./\-\s]{9,25})"
    ]

    for padrao in padroes:
        encontrado = re.search(padrao, texto, re.IGNORECASE)
        if encontrado:
            numero = digitos(encontrado.group(1))
            if len(numero) in (9, 14):
                return numero

    encontrado = re.search(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b", texto)
    if encontrado:
        return digitos(encontrado.group(0))

    encontrado = re.search(r"Tax\s*ID\s*[:\-]?\s*(\d{9})", texto, re.IGNORECASE)
    return encontrado.group(1) if encontrado else ""


def localizar_numero(texto):
    encontrado = re.search(
        r"NF[\s\-]*2026[\s\-]*\d{4}",
        texto,
        re.IGNORECASE
    )
    if not encontrado:
        return ""

    numeros = re.findall(r"\d+", encontrado.group(0))
    if len(numeros) >= 2:
        return f"NF-{numeros[-2]}-{numeros[-1]}"
    return ""


def localizar_datas(texto):
    datas = re.findall(
        r"\b(?:\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
        texto
    )

    emissao = ""
    vencimento = ""

    for linha in texto.splitlines():
        linha_lower = linha.lower()
        achadas = re.findall(
            r"\b(?:\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
            linha
        )
        if not achadas:
            continue

        if any(p in linha_lower for p in ("emissão", "emissao", "issue date", "issued")):
            emissao = normalizar_data(achadas[0])
        elif any(p in linha_lower for p in ("vencimento", "due date", "due")):
            vencimento = normalizar_data(achadas[0])

    datas_validas = [normalizar_data(d) for d in datas]
    datas_validas = [d for d in datas_validas if d]

    if not emissao and len(datas_validas) >= 1:
        emissao = datas_validas[0]
    if not vencimento and len(datas_validas) >= 2:
        vencimento = datas_validas[1]

    return emissao, vencimento


def localizar_valor(texto):
    padroes = [
        r"(?:valor\s+total|total\s+a\s+pagar|total)\s*[:\-]?\s*(?:R\$|USD|EUR|BRL)?\s*([0-9][0-9.,]*)",
        r"(?:R\$|USD|EUR)\s*([0-9][0-9.,]*)"
    ]

    linhas = texto.splitlines()

    for linha in linhas:
        for padrao in padroes:
            encontrado = re.search(padrao, linha, re.IGNORECASE)
            if encontrado:
                try:
                    return decimal_valor(encontrado.group(1))
                except ValueError:
                    continue

    return None


def localizar_moeda(texto, moeda_fornecedor):
    texto_upper = texto.upper()

    if "USD" in texto_upper or "US$" in texto_upper:
        return "USD"
    if "EUR" in texto_upper or "€" in texto_upper:
        return "EUR"
    if "BRL" in texto_upper or "R$" in texto_upper:
        return "BRL"

    moeda = str(moeda_fornecedor or "BRL").upper()
    return moeda if moeda in ("BRL", "USD", "EUR") else "BRL"


def buscar_cotacao(moeda):
    if moeda == "BRL":
        return Decimal("1.0")

    url = f"{settings.API_BASE_URL.rstrip('/')}/api/cotacao/{moeda}-BRL"
    resposta = requests.get(url, timeout=settings.TIMEOUT_SEGUNDOS)
    resposta.raise_for_status()

    dados = resposta.json()

    def procurar_numero(objeto):
        chaves_prioritarias = (
            "bid", "compra", "cotacao", "cotação",
            "valor", "rate", "price", "venda", "ask"
        )

        if isinstance(objeto, dict):
            for chave in chaves_prioritarias:
                if chave in objeto:
                    valor = procurar_numero(objeto[chave])
                    if valor is not None:
                        return valor

            for valor in objeto.values():
                encontrado = procurar_numero(valor)
                if encontrado is not None:
                    return encontrado

        elif isinstance(objeto, list):
            for item in objeto:
                encontrado = procurar_numero(item)
                if encontrado is not None:
                    return encontrado

        elif isinstance(objeto, (int, float, str)):
            try:
                numero = Decimal(str(objeto).replace(",", "."))
                if numero > 0:
                    return numero
            except InvalidOperation:
                pass

        return None

    cotacao = procurar_numero(dados)
    if cotacao is None:
        raise ValueError(f"Cotação de {moeda} não encontrada na resposta da API")

    return cotacao


async def carregar_cotacoes():
    moedas = ("USD", "EUR")
    tarefas = [
        asyncio.to_thread(buscar_cotacao, moeda)
        for moeda in moedas
    ]
    resultados = await asyncio.gather(*tarefas, return_exceptions=True)

    cotacoes = {"BRL": Decimal("1.0")}

    for moeda, resultado in zip(moedas, resultados):
        if isinstance(resultado, Exception):
            logger.error("Não foi possível obter cotação de %s: %s", moeda, resultado)
            cotacoes[moeda] = None
        else:
            cotacoes[moeda] = resultado
            logger.info("Cotação de %s obtida com sucesso", moeda)

    return cotacoes


def adicionar_planilha(workbook, nome, colunas, linhas):
    planilha = workbook.create_sheet(nome)
    planilha.append(colunas)

    for linha in linhas:
        planilha.append([linha.get(coluna, "") for coluna in colunas])

    planilha.freeze_panes = "A2"
    planilha.auto_filter.ref = planilha.dimensions

    for coluna in planilha.columns:
        letra = coluna[0].column_letter
        maior = max(
            (len(str(celula.value or "")) for celula in coluna),
            default=10
        )
        planilha.column_dimensions[letra].width = min(max(maior + 2, 12), 45)


def gerar_excel(faturas, pendencias, anomalias):
    saida = Path(settings.SAIDA_DIR)
    saida.mkdir(parents=True, exist_ok=True)

    agrupadas = defaultdict(list)
    for fatura in faturas:
        agrupadas[fatura["razao_social"]].append(fatura)

    resumo = []
    for fornecedor, itens in agrupadas.items():
        total = sum((item["valor_brl"] for item in itens), Decimal("0"))
        resumo.append({
            "razao_social": fornecedor,
            "qtd_faturas": len(itens),
            "total_brl": float(total.quantize(Decimal("0.01")))
        })

    resumo.sort(key=lambda item: item["total_brl"], reverse=True)
    faturas.sort(key=lambda item: item["numero"])
    pendencias.sort(key=lambda item: item["arquivo"])
    anomalias.sort(key=lambda item: (item["arquivo"], item["tipo"]))

    workbook = Workbook()
    workbook.remove(workbook.active)

    linhas_faturas = []
    for item in faturas:
        linha = dict(item)
        linha["valor_original"] = float(item["valor_original"])
        linha["cotacao"] = float(item["cotacao"])
        linha["valor_brl"] = float(item["valor_brl"])
        linhas_faturas.append(linha)

    adicionar_planilha(workbook, "faturas", COLUNAS_FATURAS, linhas_faturas)
    adicionar_planilha(workbook, "pendencias", COLUNAS_PENDENCIAS, pendencias)
    adicionar_planilha(workbook, "resumo_fornecedor", COLUNAS_RESUMO, resumo)
    adicionar_planilha(workbook, "anomalias", COLUNAS_ANOMALIAS, anomalias)

    caminho = saida / "relatorio_faturas.xlsx"
    workbook.save(caminho)

    logger.info("Relatório de faturas gerado: %s", caminho.name)
    return caminho


def executar_faturas():
    pasta = Path(settings.DADOS_DIR) / "faturas"
    faturas = []
    pendencias = []
    anomalias = []

    try:
        fornecedores = carregar_fornecedores()
    except Exception as erro:
        logger.exception("Erro ao carregar cadastro de fornecedores")
        return {"faturas": [], "pendencias": [], "anomalias": [], "erro": str(erro)}

    arquivos = sorted(pasta.glob("*.pdf")) if pasta.exists() else []
    if not arquivos:
        logger.error("Nenhum PDF encontrado na pasta de faturas")
        return {"faturas": [], "pendencias": [], "anomalias": [], "erro": "Nenhum PDF encontrado"}

    cotacoes = asyncio.run(carregar_cotacoes())

    for arquivo in arquivos:
        try:
            texto = extrair_texto_pdf(arquivo)
            numero = localizar_numero(texto)
            documento = localizar_documento(texto)
            emissao, vencimento = localizar_datas(texto)
            valor = localizar_valor(texto)

            motivos = []
            if not numero:
                motivos.append("Número da nota fiscal não identificado")
            if not documento:
                motivos.append("Documento do fornecedor não identificado")
            if not emissao:
                motivos.append("Data de emissão não identificada")
            if not vencimento:
                motivos.append("Data de vencimento não identificada")
            if valor is None:
                motivos.append("Valor total não identificado")

            cadastro = fornecedores.get(documento, {}) if documento else {}
            if documento and not cadastro:
                motivos.append("Fornecedor não cadastrado")

            moeda = localizar_moeda(texto, cadastro.get("moeda", "BRL"))
            cotacao = cotacoes.get(moeda)

            if moeda not in ("BRL", "USD", "EUR"):
                motivos.append(f"Moeda não suportada: {moeda}")
            elif cotacao is None:
                motivos.append(f"Cotação de {moeda} indisponível")

            if motivos:
                pendencias.append({
                    "arquivo": arquivo.name,
                    "motivo": "; ".join(motivos)
                })
                logger.warning("Fatura pendente: %s", arquivo.name)
                continue

            valor_brl = (valor * cotacao).quantize(Decimal("0.01"))

            faturas.append({
                "arquivo": arquivo.name,
                "numero": numero,
                "documento": documento,
                "razao_social": cadastro["razao_social"],
                "categoria": cadastro["categoria"],
                "emissao": emissao,
                "vencimento": vencimento,
                "moeda": moeda,
                "valor_original": valor,
                "cotacao": cotacao,
                "valor_brl": valor_brl,
                "email_contato": mascarar_email(cadastro["email"])
            })

            try:
                data_emissao = datetime.strptime(emissao, "%d/%m/%Y")
                data_vencimento = datetime.strptime(vencimento, "%d/%m/%Y")
                if data_vencimento < data_emissao:
                    anomalias.append({
                        "arquivo": arquivo.name,
                        "tipo": "VENCIMENTO_ANTERIOR",
                        "detalhe": "Data de vencimento anterior à data de emissão"
                    })
            except ValueError:
                pass

            if valor_brl > Decimal(str(settings.LIMITE_ALCADA)):
                anomalias.append({
                    "arquivo": arquivo.name,
                    "tipo": "VALOR_ALTO",
                    "detalhe": "Valor convertido excede o limite de alçada"
                })

            logger.info("Fatura processada: %s", arquivo.name)

        except Exception:
            pendencias.append({
                "arquivo": arquivo.name,
                "motivo": "PDF corrompido, ilegível ou erro durante a leitura"
            })
            logger.exception("Falha ao processar arquivo %s", arquivo.name)

    contagem = Counter(item["numero"] for item in faturas)
    for fatura in faturas:
        if contagem[fatura["numero"]] > 1:
            anomalias.append({
                "arquivo": fatura["arquivo"],
                "tipo": "NOTA_DUPLICADA",
                "detalhe": f"Número de nota fiscal duplicado: {fatura['numero']}"
            })

    try:
        caminho_excel = gerar_excel(faturas, pendencias, anomalias)
    except Exception as erro:
        logger.exception("Erro ao gerar relatório Excel")
        return {
            "faturas": faturas,
            "pendencias": pendencias,
            "anomalias": anomalias,
            "erro": str(erro)
        }

    logger.info(
        "Processamento de faturas concluído: %s válidas, %s pendências, %s anomalias",
        len(faturas), len(pendencias), len(anomalias)
    )

    return {
        "faturas": faturas,
        "pendencias": pendencias,
        "anomalias": anomalias,
        "arquivo_excel": str(caminho_excel)
    }
