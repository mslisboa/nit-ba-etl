"""Testes unitários do extractor BADEPI (sem arquivos reais)."""

from __future__ import annotations

from pathlib import Path

import pytest

from common.exceptions import FormatError
from extract.badepi import fonte as badepi_fonte


def _criar_csvs(tmp_path: Path, deposito: str, depositante: str, inventor: str = ""):
    d = tmp_path / "raw" / "badepi"
    d.mkdir(parents=True)
    (d / "badepiv12_ptn_deposito.csv").write_text(deposito, encoding="latin-1")
    (d / "badepiv12_ptn_depositante.csv").write_text(depositante, encoding="latin-1")
    (d / "badepiv12_ptn_inventor.csv").write_text(inventor, encoding="latin-1")


class TestExtractBadepi:
    def test_arquivo_ausente(self, tmp_path):
        with pytest.raises(FormatError, match="ausente"):
            badepi_fonte.extract_badepi_patentes(tmp_path)

    def test_extracao_filtra_por_instituicao(self, tmp_path):
        deposito = (
            "NO_PEDIDO;ANO;DT_DEPOSITO;NM_TITULO_PATENTE\n"
            "PI001;2020;01/01/2020;Titulo A\n"
            "PI002;2020;02/02/2020;Titulo B\n"
        )
        depositante = (
            "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\n"
            "PI001;J;Universidade Federal da Bahia - UFBA\n"
            "PI002;J;Empresa X Ltda\n"
        )
        inventor = (
            "NO_PEDIDO;NM_COMPLET_PFPJ\n"
            "PI001;Fulano de Tal\n"
        )
        _criar_csvs(tmp_path, deposito, depositante, inventor)
        rows, d = badepi_fonte.extract_badepi_patentes(tmp_path)
        assert len(rows) == 1
        assert rows[0]["deposito"]["NO_PEDIDO"] == "PI001"
        assert len(rows[0]["depositantes"]) == 1
        assert len(rows[0]["inventores"]) == 1
        assert rows[0]["asset_type"] == "patente"

    def test_sem_depositante_alvo(self, tmp_path):
        deposito = "NO_PEDIDO;ANO;DT_DEPOSITO;NM_TITULO_PATENTE\nPI001;2020;01/01/2020;Titulo A\n"
        depositante = "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\nPI001;J;Empresa X Ltda\n"
        inventor = "NO_PEDIDO;NM_COMPLET_PFPJ\n"
        _criar_csvs(tmp_path, deposito, depositante, inventor)
        rows, d = badepi_fonte.extract_badepi_patentes(tmp_path)
        assert rows == []
