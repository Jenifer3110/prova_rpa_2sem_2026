import csv
import logging
import queue
import threading
import time
from pathlib import Path

import requests
from openpyxl import load_workbook

from config import settings

logger = logging.getLogger(__name__)


def ler_faturas():
    arquivo = Path(settings.SAIDA_DIR) / "relatorio_faturas.xlsx"

    if not arquivo.exists():
        raise FileNotFoundError(
            "Relatório de faturas não encontrado. Execute primeiro: python main.py faturas"
        )

    workbook = load_workbook(arquivo, data_only=True)
    planilha = workbook["faturas"]

    cabecalho = [celula.value for celula in planilha[1]]
    faturas = []

    for valores in planilha.iter_rows(min_row=2, values_only=True):
        registro = dict(zip(cabecalho, valores))
        if registro.get("numero"):
            faturas.append(registro)

    workbook.close()
    return faturas


def enviar_fatura(fatura):
    numero = str(fatura.get("numero", ""))
    documento = str(fatura.get("documento", ""))
    vencimento = str(fatura.get("vencimento", ""))
    valor = float(fatura.get("valor_brl", 0) or 0)

    dados = {
        "numero": numero,
        "documento": documento,
        "vencimento": vencimento,
        "valor_brl": round(valor, 2)
    }

    cabecalhos = {
        "Authorization": f"Bearer {settings.ERP_TOKEN}",
        "Content-Type": "application/json"
    }

    max_tentativas = max(1, int(settings.MAX_RETRIES))
    ultima_mensagem = ""

    for tentativa in range(1, max_tentativas + 1):
        try:
            resposta = requests.post(
                settings.ERP_API_URL,
                json=dados,
                headers=cabecalhos,
                timeout=settings.TIMEOUT_SEGUNDOS
            )

            if resposta.status_code == 201:
                try:
                    retorno = resposta.json()
                except ValueError:
                    retorno = {}

                identificador = (
                    retorno.get("id")
                    or retorno.get("id_erp")
                    or retorno.get("lancamento_id")
                    or ""
                )

                return {
                    "numero": numero,
                    "status": "LANCADO",
                    "id_erp": identificador,
                    "tentativas": tentativa
                }

            if resposta.status_code == 409:
                return {
                    "numero": numero,
                    "status": "JA_LANCADO",
                    "id_erp": "",
                    "tentativas": tentativa
                }

            if resposta.status_code in (400, 401, 403, 404):
                return {
                    "numero": numero,
                    "status": f"ERRO_HTTP_{resposta.status_code}",
                    "id_erp": "",
                    "tentativas": tentativa
                }

            if resposta.status_code != 503:
                return {
                    "numero": numero,
                    "status": f"ERRO_HTTP_{resposta.status_code}",
                    "id_erp": "",
                    "tentativas": tentativa
                }

            ultima_mensagem = f"HTTP {resposta.status_code}"

        except requests.RequestException as erro:
            ultima_mensagem = type(erro).__name__

        if tentativa < max_tentativas:
            espera = 2 ** (tentativa - 1)
            logger.warning(
                "Falha temporária no lançamento %s. Nova tentativa em %s segundo(s).",
                numero,
                espera
            )
            time.sleep(espera)

    logger.error("Não foi possível lançar a fatura %s: %s", numero, ultima_mensagem)

    return {
        "numero": numero,
        "status": "FALHA_APOS_TENTATIVAS",
        "id_erp": "",
        "tentativas": max_tentativas
    }


def executar_erp():
    try:
        faturas = ler_faturas()
    except Exception:
        logger.exception("Não foi possível carregar as faturas para o ERP")
        return []

    if not faturas:
        logger.warning("Não existem faturas válidas para lançar")
        return []

    fila = queue.Queue()
    resultados = []
    bloqueio = threading.Lock()

    for fatura in faturas:
        fila.put(fatura)

    quantidade_workers = 2

    def trabalhador():
        while True:
            tarefa = fila.get()

            try:
                if tarefa is None:
                    return

                resultado = enviar_fatura(tarefa)

                with bloqueio:
                    resultados.append(resultado)

            except Exception:
                logger.exception("Erro inesperado em um trabalhador do ERP")

            finally:
                fila.task_done()

    trabalhadores = []

    for numero in range(quantidade_workers):
        thread = threading.Thread(
            target=trabalhador,
            name=f"ERP-Worker-{numero + 1}"
        )
        thread.start()
        trabalhadores.append(thread)

    fila.join()

    for _ in trabalhadores:
        fila.put(None)

    fila.join()

    for thread in trabalhadores:
        thread.join()

    resultados.sort(key=lambda item: item["numero"])

    pasta_saida = Path(settings.SAIDA_DIR)
    pasta_saida.mkdir(parents=True, exist_ok=True)

    caminho = pasta_saida / "lancamentos_erp.csv"

    with caminho.open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=["numero", "status", "id_erp", "tentativas"]
        )
        escritor.writeheader()
        escritor.writerows(resultados)

    logger.info(
        "Integração ERP concluída: %s faturas processadas",
        len(resultados)
    )

    return resultados
