"""Testes unitários do extractor SIMCC (sem rede)."""

from __future__ import annotations

import urllib.error

import pytest

from common.exceptions import ConfigurationError, ExtractionError, FormatError
from extract.simcc import fonte as simcc_fonte


class _FakeResponse:
    """Resposta mínima de urllib.request.urlopen para testes sem rede."""

    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args: object) -> bool:
        return False


class TestFetchJsonRetry:
    def test_recupera_de_502(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte.time, "sleep", lambda _: None)
        calls = {"n": 0}

        def fake_urlopen(url, timeout=60.0):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(url, 502, "Bad Gateway", {}, None)
            return _FakeResponse(b'[{"id": "r1"}]')

        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

        assert simcc_fonte._fetch_json("https://exemplo.invalid") == [{"id": "r1"}]
        assert calls["n"] == 3

    def test_esgota_tentativas_em_502(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte.time, "sleep", lambda _: None)
        calls = {"n": 0}

        def fake_urlopen(url, timeout=60.0):
            calls["n"] += 1
            raise urllib.error.HTTPError(url, 502, "Bad Gateway", {}, None)

        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

        with pytest.raises(ExtractionError):
            simcc_fonte._fetch_json("https://exemplo.invalid")
        assert calls["n"] == simcc_fonte._RETRY_ATTEMPTS

    def test_nao_repete_erro_4xx(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte.time, "sleep", lambda _: None)
        calls = {"n": 0}

        def fake_urlopen(url, timeout=60.0):
            calls["n"] += 1
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

        with pytest.raises(ExtractionError):
            simcc_fonte._fetch_json("https://exemplo.invalid")
        assert calls["n"] == 1

    def test_repete_em_falha_de_rede(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte.time, "sleep", lambda _: None)
        calls = {"n": 0}

        def fake_urlopen(url, timeout=60.0):
            calls["n"] += 1
            if calls["n"] < 2:
                raise urllib.error.URLError("connection reset")
            return _FakeResponse(b"[]")

        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

        assert simcc_fonte._fetch_json("https://exemplo.invalid") == []
        assert calls["n"] == 2

    def test_resposta_nao_json_nao_repete(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte.time, "sleep", lambda _: None)
        calls = {"n": 0}

        def fake_urlopen(url, timeout=60.0):
            calls["n"] += 1
            return _FakeResponse(b"<html>erro</html>")

        monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

        with pytest.raises(FormatError):
            simcc_fonte._fetch_json("https://exemplo.invalid")
        assert calls["n"] == 1


class TestGetBaseUrl:
    def test_default_sem_env(self):
        assert simcc_fonte.get_base_url({}) == simcc_fonte.DEFAULT_SIMCC_BASE_URL

    def test_override_por_env(self):
        env = {simcc_fonte.ENV_SIMCC_BASE_URL: "https://exemplo.invalid/api/"}
        assert simcc_fonte.get_base_url(env) == "https://exemplo.invalid/api"


class TestGetPageSize:
    def test_default_atual_e_100(self):
        assert simcc_fonte._PAGE_SIZE == 100
        assert simcc_fonte.get_page_size({}) == 100

    def test_override_por_env(self):
        env = {simcc_fonte.ENV_SIMCC_PAGE_SIZE: "250"}
        assert simcc_fonte.get_page_size(env) == 250

    def test_env_vazio_usa_default(self):
        env = {simcc_fonte.ENV_SIMCC_PAGE_SIZE: "  "}
        assert simcc_fonte.get_page_size(env) == simcc_fonte._PAGE_SIZE

    @pytest.mark.parametrize("raw", ["abc", "0", "-1", "501"])
    def test_valor_invalido_rejeita(self, raw):
        with pytest.raises(ConfigurationError):
            simcc_fonte.get_page_size({simcc_fonte.ENV_SIMCC_PAGE_SIZE: raw})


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

    def test_page_size_aplicado_na_url(self, monkeypatch):
        captured = []

        def fake_fetch(url):
            captured.append(url)
            if "/institution" in url:
                return [{"id": "inst-1", "acronym": "UFBA"}]
            if "page=1" in url:
                return [{"id": "r1"}, {"id": "r2"}]
            return []

        monkeypatch.setattr(simcc_fonte, "_fetch_json", fake_fetch)
        rows, _ = simcc_fonte.extract_pesquisadores(
            "https://exemplo.invalid/api", {"UFBA"}, page_size=2
        )
        assert len(rows) == 2
        researcher_urls = [u for u in captured if "/researchers" in u]
        assert researcher_urls
        assert all("lenght=2" in u for u in researcher_urls)

    def test_instituicao_ausente(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte, "_fetch_json", lambda url: [])
        rows, pairs = simcc_fonte.extract_pesquisadores("https://exemplo.invalid/api", {"UFBA"})
        assert rows == []
        assert pairs == []

    def test_resposta_invalida(self, monkeypatch):
        monkeypatch.setattr(simcc_fonte, "_fetch_json", lambda url: "nao-lista")
        with pytest.raises(FormatError):
            simcc_fonte.extract_pesquisadores("https://exemplo.invalid/api", {"UFBA"})
