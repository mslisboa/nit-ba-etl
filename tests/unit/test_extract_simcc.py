"""Testes unitários do extractor SIMCC (sem rede)."""

from __future__ import annotations

import pytest

from common.exceptions import FormatError
from extract.simcc import fonte as simcc_fonte


class TestGetBaseUrl:
    def test_default_sem_env(self):
        assert simcc_fonte.get_base_url({}) == simcc_fonte.DEFAULT_SIMCC_BASE_URL

    def test_override_por_env(self):
        env = {simcc_fonte.ENV_SIMCC_BASE_URL: "https://exemplo.invalid/api/"}
        assert simcc_fonte.get_base_url(env) == "https://exemplo.invalid/api"


class TestTargetInstitutionIds:
    def test_filtra_por_sigla(self):
        insts = [
            {"id": "1", "acronym": "UFBA"},
            {"id": "2", "acronym": "IFBA"},
            {"id": "3", "acronym": "ufba"},  # case-insensitive
        ]
        pairs = simcc_fonte._target_institution_ids(insts, {"UFBA"})
        assert len(pairs) == 2
        assert all(a == "UFBA" for _, a in pairs)


class TestExtractPesquisadores:
    def test_paginacao_por_instituicao(self, monkeypatch):
        insts = [{"id": "inst-1", "acronym": "UFBA"}]
        monkeypatch.setattr(simcc_fonte, "_PAGE_SIZE", 2)

        def fake_fetch(url):
            if url.endswith("/institution?page=1&lenght=500"):
                return insts
            if "page=1" in url:
                return [{"id": "r1"}, {"id": "r2"}]
            if "page=2" in url:
                return [{"id": "r3"}]
            return []

        monkeypatch.setattr(simcc_fonte, "_fetch_json", fake_fetch)
        rows, pairs = simcc_fonte.extract_pesquisadores("https://exemplo.invalid/api", {"UFBA"})
        assert len(rows) == 3
        assert pairs == [("inst-1", "UFBA")]
        ids = [r["id"] for r in rows]
        assert ids == ["r1", "r2", "r3"]

    def test_instituicao_ausente(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte, "_fetch_json", lambda url: [])
        rows, pairs = simcc_fonte.extract_pesquisadores("https://exemplo.invalid/api", {"UFBA"})
        assert rows == []
        assert pairs == []

    def test_resposta_invalida(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte, "_fetch_json", lambda url: "nao-lista")
        with pytest.raises(FormatError):
            simcc_fonte.extract_pesquisadores("https://exemplo.invalid/api", {"UFBA"})
