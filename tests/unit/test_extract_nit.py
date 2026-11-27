"""Testes unitários dos extractors DATANIT e manual (sem rede/arquivo real)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from common.exceptions import FormatError
from extract.datanit import fonte as datanit_fonte
from extract.nit import manual as nit_manual


class TestDatanitGetCsvUrl:
    def test_default_sem_env(self):
        assert datanit_fonte.get_csv_url({}) == datanit_fonte.DEFAULT_DATANIT_CSV_URL

    def test_override_por_env(self):
        env = {datanit_fonte.ENV_DATANIT_URL: "https://exemplo.invalid/csv"}
        assert datanit_fonte.get_csv_url(env) == "https://exemplo.invalid/csv"


class TestDatanitExtract:
    def test_filtra_uf_ba(self, monkeypatch):
        csv_text = (
            "Universidade,Sigla Universidade,UF,Pública ou Privada,Nit (Nome)\n"
            "Uni A,UA,BA,Pública,NIT A\n"
            "Uni B,UB,SP,Privada,NIT B\n"
            "Uni C,UC,BA,Privada,-\n"
        )
        monkeypatch.setattr(datanit_fonte, "_fetch_text", lambda url: csv_text)
        rows, url = datanit_fonte.extract_datanit({})
        assert len(rows) == 2
        assert all(r["UF"] == "BA" for r in rows)

    def test_csv_sem_cabecalho(self, monkeypatch):
        monkeypatch.setattr(datanit_fonte, "_fetch_text", lambda url: "")
        with pytest.raises(FormatError, match="cabeçalho"):
            datanit_fonte.extract_datanit({})


class TestManualExtract:
    def test_arquivo_ausente(self, tmp_path):
        with pytest.raises(FormatError, match="ausente"):
            nit_manual.extract_manual(tmp_path)

    def test_leitura_ok(self, tmp_path):
        d = tmp_path / "raw" / "nit"
        d.mkdir(parents=True)
        (d / "manual_nits.csv").write_text(
            "Universidade,Sigla Universidade,UF,Pública ou Privada,Nit (Nome)\n"
            "Inst X,IX,BA,Pública,NIT X\n",
            encoding="utf-8",
        )
        rows, path = nit_manual.extract_manual(tmp_path)
        assert len(rows) == 1
        assert path == tmp_path / "raw" / "nit" / "manual_nits.csv"

    def test_csv_sem_cabecalho(self, tmp_path):
        d = tmp_path / "raw" / "nit"
        d.mkdir(parents=True)
        (d / "manual_nits.csv").write_text("", encoding="utf-8")
        with pytest.raises(FormatError, match="cabeçalho"):
            nit_manual.extract_manual(tmp_path)
