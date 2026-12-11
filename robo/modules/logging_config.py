import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import settings


def configurar_logging():
    pasta_logs = Path(getattr(settings, "LOGS_DIR", Path(settings.SAIDA_DIR) / "logs"))
    pasta_logs.mkdir(parents=True, exist_ok=True)

    arquivo_log = pasta_logs / "robo.log"

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(threadName)s | %(message)s",
        datefmt="%d/%m/%Y %H:%M:%S",
    )

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Evita duplicar handlers se a configuração for chamada novamente.
    if logger.handlers:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

    arquivo = RotatingFileHandler(
        arquivo_log,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    arquivo.setFormatter(formato)

    console = logging.StreamHandler()
    console.setFormatter(formato)

    logger.addHandler(arquivo)
    logger.addHandler(console)

    return logger
