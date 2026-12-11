from __future__ import annotations

import csv
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from config import settings

logger = logging.getLogger(__name__)

COLUNAS_SAIDA = [
    "lote", "id_pagamento", "cnpj", "valor", "vencimento", "status"
]


def somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def validar_cnpj(valor: str) -> bool:
    numeros = somente_digitos(valor)
    if len(numeros) != 14 or len(set(numeros)) == 1:
        return False

    def digito(base: str, pesos: list[int]) -> str:
        soma = sum(int(n) * p for n, p in zip(base, pesos))
        resto = soma % 11
        return str(0 if resto < 2 else 11 - resto)

    primeiro = digito(numeros[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    segundo = digito(
        numeros[:12] + primeiro,
        [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2],
    )
    return numeros[-2:] == primeiro + segundo


def formatar_cnpj(valor: str) -> str:
    n = somente_digitos(valor)
    if len(n) != 14:
        return str(valor or "").strip()
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


def converter_valor(valor: str) -> Decimal:
    texto = str(valor or "").strip()
    texto = texto.replace("R$", "").replace(" ", "")
    if not texto:
        raise ValueError("Valor vazio")

    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError("Valor não numérico") from exc

    if not numero.is_finite():
        raise ValueError("Valor não numérico")
    return numero


def normalizar_data(valor: str) -> str:
    texto = str(valor or "").strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).strftime("%d/%m/%Y")
        except ValueError:
            continue
    raise ValueError("Data inválida")


def carregar_categorias(caminho: Path) -> dict[str, str]:
    categorias: dict[str, str] = {}
    if not caminho.exists():
        logger.error("Planilha de fornecedores não encontrada.")
        return categorias

    workbook = load_workbook(caminho, read_only=True, data_only=True)
    try:
        planilha = workbook["fornecedores"] if "fornecedores" in workbook.sheetnames else workbook.active
        linhas = planilha.iter_rows(values_only=True)
        cabecalho = next(linhas, None)
        if not cabecalho:
            return categorias

        indices = {str(nome).strip().lower(): i for i, nome in enumerate(cabecalho) if nome}
        idx_documento = indices.get("documento")
        idx_categoria = indices.get("categoria")
        if idx_documento is None or idx_categoria is None:
            logger.error("Colunas documento/categoria ausentes na planilha.")
            return categorias

        for linha in linhas:
            if len(linha) <= max(idx_documento, idx_categoria):
                continue
            documento = somente_digitos(str(linha[idx_documento] or ""))
            categoria = str(linha[idx_categoria] or "").strip()
            if documento and categoria:
                categorias[documento] = categoria
    finally:
        workbook.close()
    return categorias


def processar_lote(arquivo: Path, categorias: dict[str, str]) -> list[dict[str, str]]:
    resultados: list[dict[str, str]] = []
    try:
        with arquivo.open("r", encoding="utf-8-sig", newline="") as entrada:
            leitor = csv.DictReader(entrada, delimiter=";")
            obrigatorias = {
                "id_pagamento", "cnpj_fornecedor", "valor", "vencimento"
            }
            if not leitor.fieldnames or not obrigatorias.issubset(leitor.fieldnames):
                logger.error("Cabeçalho inválido no arquivo %s.", arquivo.name)
                return resultados

            interrompido = False
            for linha in leitor:
                identificador = str(linha.get("id_pagamento") or "").strip()
                cnpj_original = str(linha.get("cnpj_fornecedor") or "").strip()
                valor_original = str(linha.get("valor") or "").strip()
                vencimento_original = str(linha.get("vencimento") or "").strip()

                if interrompido:
                    resultados.append({
                        "lote": arquivo.stem,
                        "id_pagamento": identificador,
                        "cnpj": cnpj_original,
                        "valor": "",
                        "vencimento": "",
                        "status": "NAO_PROCESSADO",
                    })
                    continue

                try:
                    valor = converter_valor(valor_original)
                    if valor <= 0:
                        raise ValueError("Valor deve ser maior que zero")
                except ValueError:
                    resultados.append({
                        "lote": arquivo.stem,
                        "id_pagamento": identificador,
                        "cnpj": cnpj_original,
                        "valor": "",
                        "vencimento": "",
                        "status": "ERRO_CRITICO",
                    })
                    logger.error("Valor inválido em um pagamento do lote %s.", arquivo.stem)
                    interrompido = True
                    continue

                try:
                    vencimento = normalizar_data(vencimento_original)
                except ValueError:
                    resultados.append({
                        "lote": arquivo.stem,
                        "id_pagamento": identificador,
                        "cnpj": cnpj_original,
                        "valor": f"{valor:.2f}",
                        "vencimento": "",
                        "status": "REJEITADO_CADASTRO",
                    })
                    logger.warning("Data inválida em um pagamento do lote %s.", arquivo.stem)
                    continue

                if not validar_cnpj(cnpj_original):
                    status = "REJEITADO_CADASTRO"
                    cnpj_saida = cnpj_original
                else:
                    cnpj_saida = formatar_cnpj(cnpj_original)
                    categoria = categorias.get(somente_digitos(cnpj_original), "")
                    if valor > Decimal(str(settings.LIMITE_ALCADA)):
                        status = "AUDITORIA"
                    elif (
                        categoria.strip().lower() == "marketing"
                        and valor > Decimal(str(settings.LIMITE_MARKETING))
                    ):
                        status = "AUDITORIA"
                    else:
                        status = "APROVADO"

                resultados.append({
                    "lote": arquivo.stem,
                    "id_pagamento": identificador,
                    "cnpj": cnpj_saida,
                    "valor": f"{valor:.2f}",
                    "vencimento": vencimento,
                    "status": status,
                })

                if status in {"AUDITORIA", "REJEITADO_CADASTRO"}:
                    logger.warning(
                        "Pagamento %s do lote %s: %s.",
                        identificador, arquivo.stem, status
                    )
                else:
                    logger.info(
                        "Pagamento %s do lote %s processado: %s.",
                        identificador, arquivo.stem, status
                    )

    except (OSError, csv.Error, UnicodeError) as exc:
        logger.exception("Falha ao ler o arquivo de lote %s: %s", arquivo.name, exc)

    return resultados


def executar_lotes() -> list[dict[str, str]]:
    pasta_lotes = settings.DADOS_DIR / "lotes"
    arquivo_fornecedores = settings.DADOS_DIR / "fornecedores.xlsx"
    arquivo_saida = settings.SAIDA_DIR / "lote_resultado.csv"

    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)
    categorias = carregar_categorias(arquivo_fornecedores)
    arquivos = sorted(pasta_lotes.glob("*.csv")) if pasta_lotes.exists() else []

    if not arquivos:
        logger.error("Nenhum arquivo CSV encontrado na pasta de lotes.")
        return []

    resultados: list[dict[str, str]] = []
    for arquivo in arquivos:
        resultados.extend(processar_lote(arquivo, categorias))

    try:
        with arquivo_saida.open("w", encoding="utf-8-sig", newline="") as saida:
            escritor = csv.DictWriter(saida, fieldnames=COLUNAS_SAIDA)
            escritor.writeheader()
            escritor.writerows(resultados)
    except OSError as exc:
        logger.exception("Não foi possível salvar o resultado dos lotes: %s", exc)
        return []

    logger.info(
        "Processamento de lotes concluído. Registros: %d.",
        len(resultados)
    )
    print(f"Pagamentos processados: {len(resultados)}")
    print(f"Arquivo gerado: {arquivo_saida}")
    return resultados
