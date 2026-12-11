import csv
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path

from config import settings

logger = logging.getLogger(__name__)


def contar_status(nome_arquivo, campo="status"):
    caminho = Path(settings.SAIDA_DIR) / nome_arquivo
    contagens = {}
    if not caminho.exists():
        return contagens

    try:
        with caminho.open("r", encoding="utf-8-sig", newline="") as arquivo:
            leitor = csv.DictReader(arquivo)
            for linha in leitor:
                status = str(linha.get(campo, "SEM_STATUS")).strip()
                contagens[status] = contagens.get(status, 0) + 1
    except Exception:
        logger.exception("Erro ao ler resumo de %s", nome_arquivo)
    return contagens


def formatar_contagens(titulo, contagens):
    linhas = [titulo]
    if not contagens:
        linhas.append("- Nenhum registro disponível.")
    else:
        for status, quantidade in sorted(contagens.items()):
            linhas.append(f"- {status}: {quantidade}")
    return "\n".join(linhas)


def montar_mensagem():
    mensagem = EmailMessage()
    mensagem["Subject"] = "[RPA ContaFacil] Resumo da execucao"
    mensagem["From"] = settings.EMAIL_REMETENTE
    mensagem["To"] = settings.EMAIL_DESTINATARIO

    secoes = [
        "Resumo da execução do robô ContaFácil",
        "",
        formatar_contagens(
            "Pagamentos por status:",
            contar_status("lote_resultado.csv"),
        ),
        "",
        formatar_contagens(
            "Lançamentos ERP:",
            contar_status("lancamentos_erp.csv"),
        ),
        "",
        formatar_contagens(
            "Aprovações do portal:",
            contar_status("portal_aprovacoes.csv"),
        ),
    ]

    caminho_faturas = Path(settings.SAIDA_DIR) / "relatorio_faturas.xlsx"
    if caminho_faturas.exists():
        try:
            from openpyxl import load_workbook
            planilha = load_workbook(caminho_faturas, read_only=True, data_only=True)
            secoes.extend(["", "Relatório de faturas:"])
            for nome in ("faturas", "pendencias", "anomalias"):
                if nome in planilha.sheetnames:
                    aba = planilha[nome]
                    total = max(0, aba.max_row - 1)
                    secoes.append(f"- {nome}: {total} registro(s)")
            planilha.close()
        except Exception:
            logger.exception("Não foi possível resumir a planilha de faturas.")

    caminho_catalogo = Path(settings.SAIDA_DIR) / "catalogo.csv"
    if caminho_catalogo.exists():
        try:
            with caminho_catalogo.open("r", encoding="utf-8-sig", newline="") as arquivo:
                total_catalogo = sum(1 for _ in csv.DictReader(arquivo))
            secoes.extend(["", f"Produtos coletados do catálogo: {total_catalogo}"])
        except Exception:
            logger.exception("Não foi possível contar produtos do catálogo.")

    secoes.extend([
        "",
        "Mensagem gerada automaticamente pelo RPA ContaFácil.",
    ])
    mensagem.set_content("\n".join(secoes))

    if caminho_faturas.exists():
        with caminho_faturas.open("rb") as anexo:
            mensagem.add_attachment(
                anexo.read(),
                maintype="application",
                subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                filename=caminho_faturas.name,
            )

    return mensagem


def executar_email():
    obrigatorios = (
        settings.SMTP_HOST,
        settings.SMTP_PORT,
        settings.EMAIL_REMETENTE,
        settings.EMAIL_DESTINATARIO,
    )
    if not all(obrigatorios):
        logger.error("Configurações SMTP/remetente/destinatário incompletas.")
        return 1

    try:
        mensagem = montar_mensagem()
        porta = int(settings.SMTP_PORT)

        with smtplib.SMTP(
            settings.SMTP_HOST,
            porta,
            timeout=settings.TIMEOUT_SEGUNDOS,
        ) as servidor:
            servidor.ehlo()

            if porta == 587 or settings.MODO_PRODUCAO:
                servidor.starttls()
                servidor.ehlo()

            senha = getattr(settings, "EMAIL_SENHA", "")
            if senha:
                servidor.login(settings.EMAIL_REMETENTE, senha)

            servidor.send_message(mensagem)

        logger.info("E-mail de resumo enviado com sucesso.")
        return 0

    except Exception:
        logger.exception("Falha ao enviar e-mail de resumo.")
        return 1


if __name__ == "__main__":
    raise SystemExit(executar_email())
