"""Testes unitários do extractor SEI (sem rede).

Cobre a montagem de URL de consulta e a interpretação de respostas
sintéticas; nenhuma requisição real é feita (architecture.md §12).
"""

from __future__ import annotations

import urllib.parse

import pytest

from common.exceptions import FormatError
from extract.territorios import sei


class TestGetLayerUrl:
    def test_default_sem_env(self):
        assert sei.get_layer_url({}) == sei.DEFAULT_TI_MUN_LAYER_URL

    def test_override_por_env(self):
        env = {sei.ENV_SEI_LAYER_URL: "https://exemplo.invalid/FeatureServer/9"}
        assert sei.get_layer_url(env).endswith("FeatureServer/9")


class TestBuildQueryUrl:
    def test_url_inclui_parametros_obrigatorios(self):
        url = sei._build_query_url("https://exemplo.invalid/0", offset=10)
        parsed = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        assert parsed["where"] == ["1=1"]
        assert parsed["returnGeometry"] == ["false"]
        assert parsed["resultOffset"] == ["10"]
        assert "codigomunicipio" in parsed["outFields"][0]
        assert "nometerrritorioidentidade" in parsed["outFields"][0]
        assert parsed["f"] == ["json"]


class TestPageFeatures:
    def test_resposta_valida(self, monkeypatch):
        monkeypatch.setattr(
            sei,
            "_fetch_json",
            lambda url: {
                "features": [{"attributes": {"codigomunicipio": "2900100"}}],
                "exceededTransferLimit": False,
            },
        )
        features, exceeded = sei._page_features("url")
        assert features == [{"attributes": {"codigomunicipio": "2900100"}}]
        assert exceeded is False

    def test_sem_features(self, monkeypatch):
        monkeypatch.setattr(sei, "_fetch_json", lambda url: {"fields": []})
        with pytest.raises(FormatError, match="features"):
            sei._page_features("url")

    def test_feature_sem_atributos(self, monkeypatch):
        monkeypatch.setattr(sei, "_fetch_json", lambda url: {"features": [{}]})
        with pytest.raises(FormatError, match="attributes"):
            sei._page_features("url")


class TestExtractMunicipiosTis:
    def test_pagina_unica(self, monkeypatch):
        calls: list[str] = []

        def fake_page(url):
            calls.append(url)
            return [
                {"attributes": {"codigomunicipio": "2900100"}},
                {"attributes": {"codigomunicipio": "2900209"}},
            ], False

        monkeypatch.setattr(sei, "_page_features", fake_page)
        features, url = sei.extract_municipios_tis("https://exemplo.invalid/0")
        assert len(features) == 2
        assert len(calls) == 1
        assert url == "https://exemplo.invalid/0"

    def test_paginacao_continuada(self, monkeypatch):
        urls: list[str] = []

        def fake_page(url):
            urls.append(url)
            if len(urls) == 1:
                return [{"attributes": {"n": 1}}], True
            return [{"attributes": {"n": 2}}], False

        monkeypatch.setattr(sei, "_page_features", fake_page)
        features, _ = sei.extract_municipios_tis("https://exemplo.invalid/0")
        assert len(features) == 2
        # A segunda chamada avança o resultOffset para além da primeira página.
        assert "resultOffset=1" in urls[1]

    def test_default_usa_url_configurada(self, monkeypatch):
        observed: dict = {}

        def fake_page(url):
            observed["url"] = url
            return [], False

        monkeypatch.setattr(sei, "_page_features", fake_page)
        monkeypatch.setenv(sei.ENV_SEI_LAYER_URL, "https://exemplo.invalid/0")
        _features, url = sei.extract_municipios_tis(None)
        assert url == "https://exemplo.invalid/0"
