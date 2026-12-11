import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import settings
from modules import lotes, faturas
from modules.estado import EstadoExecucao


class TestValidacaoLotes(unittest.TestCase):
    def test_cnpj_valido(self):
        self.assertTrue(lotes.validar_cnpj("11.222.333/0001-81"))

    def test_cnpj_invalido(self):
        self.assertFalse(lotes.validar_cnpj("11.222.333/0001-80"))

    def test_valor_brasileiro(self):
        self.assertEqual(str(lotes.converter_valor("R$ 1.234,56")), "1234.56")

    def test_valor_invalido(self):
        with self.assertRaises(ValueError):
            lotes.converter_valor("abc")

    def test_data_brasileira(self):
        self.assertEqual(lotes.normalizar_data("10/12/2026"), "10/12/2026")

    def test_data_iso(self):
        self.assertEqual(lotes.normalizar_data("2026-12-10"), "10/12/2026")

    def test_data_invalida(self):
        with self.assertRaises(ValueError):
            lotes.normalizar_data("31/02/2026")


class TestLeituraFaturas(unittest.TestCase):
    def test_valor_com_milhar(self):
        self.assertEqual(faturas.decimal_valor("R$ 1.234,56").as_tuple().exponent, -2)
        self.assertEqual(str(faturas.decimal_valor("R$ 1.234,56")), "1234.56")

    def test_valor_internacional(self):
        self.assertEqual(str(faturas.decimal_valor("USD 1,234.56")), "1234.56")

    def test_valor_zero_rejeitado(self):
        with self.assertRaises(ValueError):
            faturas.decimal_valor("0,00")

    def test_numero_fatura(self):
        self.assertEqual(
            faturas.localizar_numero("Fatura NF-2026-0109"),
            "NF-2026-0109",
        )

    def test_numero_ausente(self):
        self.assertEqual(faturas.localizar_numero("Documento sem n?mero"), "")

    def test_localizar_total(self):
        self.assertEqual(
            faturas.localizar_valor("Valor total: R$ 1.234,56"),
            faturas.decimal_valor("1234,56"),
        )


class TestEstadoExecucao(unittest.TestCase):
    def test_salvar_e_recarregar_etapa(self):
        with tempfile.TemporaryDirectory() as pasta:
            with patch.object(settings, "ESTADO_DIR", pasta):
                estado = EstadoExecucao()
                self.assertFalse(estado.concluida("catalogo"))
                estado.marcar_concluida("catalogo")

                recarregado = EstadoExecucao()
                self.assertTrue(recarregado.concluida("catalogo"))

    def test_nao_duplica_etapa(self):
        with tempfile.TemporaryDirectory() as pasta:
            with patch.object(settings, "ESTADO_DIR", pasta):
                estado = EstadoExecucao()
                estado.marcar_concluida("lote")
                estado.marcar_concluida("lote")
                self.assertEqual(estado.dados["etapas_concluidas"], ["lote"])


if __name__ == "__main__":
    unittest.main()
