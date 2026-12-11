import csv
import logging
import re
from datetime import datetime
from pathlib import Path

import pyautogui

from config import settings

logger = logging.getLogger(__name__)


def localizar_janela():
    try:
        import pygetwindow
        janelas = pygetwindow.getWindowsWithTitle("ERP Legado - Contas a Pagar")
        for janela in janelas:
            if janela.title.strip() == "ERP Legado - Contas a Pagar":
                if janela.isMinimized:
                    janela.restore()
                janela.activate()
                return janela
    except Exception:
        logger.exception("Erro ao localizar a janela do ERP desktop.")
    return None


def ler_pagamentos_aprovados():
    arquivo = Path(settings.SAIDA_DIR) / "lote_resultado.csv"
    if not arquivo.exists():
        logger.error("Arquivo de resultado dos lotes não encontrado: %s", arquivo)
        return []

    pagamentos = []
    with arquivo.open("r", encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        for linha in leitor:
            if linha.get("status", "").strip().upper() != "APROVADO":
                continue
            pagamentos.append(linha)
    return pagamentos


def mascarar_cnpj(cnpj):
    numeros = re.sub(r"\D", "", str(cnpj))
    if len(numeros) != 14:
        raise ValueError(f"CNPJ inv?lido: {cnpj}")
    return (
        f"{numeros[:2]}.{numeros[2:5]}.{numeros[5:8]}/"
        f"{numeros[8:12]}-{numeros[12:]}"
    )


def ids_ja_lancados():
    arquivo = Path(__file__).resolve().parents[2] / "sistema" / "registros" / "erp_desktop.csv"
    if not arquivo.exists():
        return set()
    with arquivo.open("r", encoding="utf-8", newline="") as f:
        return {
            linha["id_pagamento"]
            for linha in csv.DictReader(f)
            if linha.get("id_pagamento")
        }


def executar_desktop():
    import time
    from decimal import Decimal, InvalidOperation

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.4

    saida = Path(settings.SAIDA_DIR)
    evidencias = saida / "evidencias"
    evidencias.mkdir(parents=True, exist_ok=True)

    pagamentos = ler_pagamentos_aprovados()
    if not pagamentos:
        logger.info("Nenhum pagamento aprovado para o ERP desktop.")
        return 0

    janela = localizar_janela()
    if janela is None:
        logger.error(
            "Janela do ERP desktop n?o encontrada. Nenhuma informa??o foi digitada."
        )
        return 1

    try:
        if janela.isMinimized:
            janela.restore()
        janela.activate()
        time.sleep(0.5)

        pyautogui.screenshot().save(evidencias / "desktop_antes.png")

        # O formul?rio possui geometria fixa de 480x300.
        # O primeiro campo fica abaixo do t?tulo, ? direita dos r?tulos.
        pyautogui.click(janela.left + 250, janela.top + 90)

        ids = ids_ja_lancados()
        quantidade = 0

        for linha in pagamentos:
            identificador = linha["id_pagamento"].strip()

            if identificador in ids:
                logger.info("Pagamento j? registrado no desktop; ignorado: %s", identificador)
                continue

            try:
                cnpj = mascarar_cnpj(linha["cnpj"])
                valor = f"{Decimal(linha['valor'].replace(',', '.')):.2f}".replace(".", ",")
                vencimento = datetime.strptime(
                    linha["vencimento"], "%d/%m/%Y"
                ).strftime("%d/%m/%Y")
            except (ValueError, InvalidOperation, KeyError) as erro:
                logger.error("Dados inv?lidos para %s: %s", identificador, erro)
                return 1

            campos = [identificador, cnpj, valor, vencimento]

            for campo in campos:
                pyautogui.hotkey("ctrl", "a")
                pyautogui.write(campo, interval=0.02)
                pyautogui.press("tab")

            # O TAB ap?s vencimento posiciona o foco no bot?o Salvar.
            pyautogui.press("enter")

            caminho_registro = (
                Path(__file__).resolve().parents[2]
                / "sistema" / "registros" / "erp_desktop.csv"
            )

            confirmado = False
            limite = time.monotonic() + 3
            while time.monotonic() < limite:
                if caminho_registro.exists():
                    registrados = ids_ja_lancados()
                    if identificador in registrados:
                        confirmado = True
                        ids.add(identificador)
                        break
                time.sleep(0.1)

            if not confirmado:
                pyautogui.screenshot().save(
                    evidencias / f"desktop_erro_{identificador}.png"
                )
                logger.error(
                    "N?o foi poss?vel confirmar o registro de %s. "
                    "Execu??o interrompida para evitar duplicidade.",
                    identificador
                )
                return 1

            quantidade += 1
            logger.info("Pagamento registrado no desktop: %s", identificador)
            pyautogui.screenshot().save(
                evidencias / f"desktop_depois_{identificador}.png"
            )

        pyautogui.screenshot().save(evidencias / "desktop_depois.png")
        logger.info("Automa??o desktop conclu?da. Registros novos: %s", quantidade)
        return 0

    except pyautogui.FailSafeException:
        logger.warning("Execu??o interrompida pelo mecanismo FAILSAFE do PyAutoGUI.")
        return 130
    except Exception:
        logger.exception("Falha na automa??o desktop.")
        pyautogui.screenshot().save(evidencias / "desktop_erro.png")
        return 1


if __name__ == "__main__":
    raise SystemExit(executar_desktop())
