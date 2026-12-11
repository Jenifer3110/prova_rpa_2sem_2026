"""Configurações centralizadas do robô ContaFacil."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def bool_env(nome: str, padrao: bool = False) -> bool:
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "yes", "sim", "on"}


def float_env(nome: str, padrao: float) -> float:
    valor = os.getenv(nome)
    return float(valor.replace(",", ".")) if valor else padrao


BOT_NAME = os.getenv("BOT_NAME", "ContaFacilBot")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
TIMEOUT_SEGUNDOS = int(os.getenv("TIMEOUT_SEGUNDOS", "20"))
MODO_PRODUCAO = bool_env("MODO_PRODUCAO")

PORTAL_USUARIO = os.getenv("PORTAL_USUARIO", "")
PORTAL_SENHA = os.getenv("PORTAL_SENHA", "")
ERP_TOKEN = os.getenv("ERP_TOKEN", "")
RA = os.getenv("RA", "")

PORTAL_URL = os.getenv("PORTAL_URL", "http://localhost:8000/portal/login.html")
CATALOGO_URL = os.getenv("CATALOGO_URL", "http://localhost:8000/catalogo/")
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
ERP_API_URL = os.getenv("ERP_API_URL", f"{API_BASE_URL}/api/erp/lancamentos")

SMTP_HOST = os.getenv("SMTP_HOST", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
EMAIL_REMETENTE = os.getenv("EMAIL_REMETENTE", "")
EMAIL_DESTINATARIO = os.getenv("EMAIL_DESTINATARIO", "")
EMAIL_SENHA = os.getenv("EMAIL_SENHA", "")

LIMITE_ALCADA = float_env("LIMITE_ALCADA", 10000.00)
LIMITE_MARKETING = float_env("LIMITE_MARKETING", 5000.00)

DADOS_DIR = (BASE_DIR / os.getenv("CAMINHO_DADOS", "../dados")).resolve()
SAIDA_DIR = (BASE_DIR / "saida").resolve()
ESTADO_DIR = (BASE_DIR / "estado").resolve()
LOGS_DIR = (BASE_DIR / "logs").resolve()


def exibir_configuracoes() -> None:
    valores = {
        "BOT_NAME": BOT_NAME,
        "MAX_RETRIES": MAX_RETRIES,
        "TIMEOUT_SEGUNDOS": TIMEOUT_SEGUNDOS,
        "MODO_PRODUCAO": MODO_PRODUCAO,
        "PORTAL_USUARIO": PORTAL_USUARIO,
        "PORTAL_SENHA": "********" if PORTAL_SENHA else "(não configurada)",
        "ERP_TOKEN": "********" if ERP_TOKEN else "(não configurado)",
        "RA": RA,
        "PORTAL_URL": PORTAL_URL,
        "CATALOGO_URL": CATALOGO_URL,
        "API_BASE_URL": API_BASE_URL,
        "ERP_API_URL": ERP_API_URL,
        "SMTP_HOST": SMTP_HOST,
        "SMTP_PORT": SMTP_PORT,
        "EMAIL_REMETENTE": EMAIL_REMETENTE,
        "EMAIL_DESTINATARIO": EMAIL_DESTINATARIO,
        "EMAIL_SENHA": "********" if EMAIL_SENHA else "(não configurada)",
        "LIMITE_ALCADA": LIMITE_ALCADA,
        "LIMITE_MARKETING": LIMITE_MARKETING,
        "DADOS_DIR": str(DADOS_DIR),
        "SAIDA_DIR": str(SAIDA_DIR),
    }
    print("\n=== CONFIGURAÇÕES DO ROBÔ ===")
    for nome, valor in valores.items():
        print(f"{nome}: {valor} ({type(valor).__name__})")
