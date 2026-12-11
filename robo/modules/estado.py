import json
import logging
import os
from pathlib import Path

from config import settings

logger = logging.getLogger(__name__)


class EstadoExecucao:
    """Registra etapas concluídas para permitir retomada do fluxo."""

    def __init__(self):
        self.pasta = Path(settings.ESTADO_DIR)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.arquivo = self.pasta / "estado.json"
        self.dados = self._carregar()

    def _carregar(self):
        if not self.arquivo.exists():
            return {"etapas_concluidas": []}

        try:
            with self.arquivo.open("r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            if not isinstance(dados, dict):
                raise ValueError("Formato de estado inválido.")
            etapas = dados.get("etapas_concluidas", [])
            if not isinstance(etapas, list):
                raise ValueError("Lista de etapas inválida.")
            return {"etapas_concluidas": etapas}
        except Exception:
            logger.exception(
                "Arquivo de estado inválido. Um estado novo será iniciado."
            )
            return {"etapas_concluidas": []}

    def _salvar(self):
        temporario = self.arquivo.with_suffix(".tmp")
        try:
            with temporario.open("w", encoding="utf-8") as arquivo:
                json.dump(
                    self.dados,
                    arquivo,
                    ensure_ascii=False,
                    indent=2,
                )
                arquivo.flush()
                os.fsync(arquivo.fileno())
            temporario.replace(self.arquivo)
        except Exception:
            logger.exception("Não foi possível salvar o estado da execução.")
            raise

    def concluida(self, etapa):
        return etapa in self.dados["etapas_concluidas"]

    def marcar_concluida(self, etapa):
        if etapa not in self.dados["etapas_concluidas"]:
            self.dados["etapas_concluidas"].append(etapa)
            self._salvar()

    def limpar(self):
        self.dados = {"etapas_concluidas": []}
        if self.arquivo.exists():
            self.arquivo.unlink()
