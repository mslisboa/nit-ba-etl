"""Testes unitários da transformação de PI (dados sintéticos)."""

from __future__ import annotations

import pytest

from transform.propriedade_intelectual import (
    identificar_instituicao,
    transform,
    validate,
)


def registro(no_pedido="PI001", titulo="Titulo", instituicao="Universidade Federal da Bahia - UFBA", inventor="Fulano"):
    dep = {"NO_PEDIDO": no_pedido, "NM_TITULO_PATENTE": titulo, "DT_DEPOSITO": "01/01/2020"}
    depositantes = [{"CD_TIPO_PFPJ": "J", "NM_COMPLET_PFPJ": instituicao}] if instituicao else []
    inventores = [{"NM_COMPLET_PFPJ": inventor}] if inventor else []
    return {
        "asset_type": "patente",
        "deposito": dep,
        "depositantes": depositantes,
        "inventores": inventores,
    }


class TestIdentificarInstituicao:
    def test_ufba(self):
        assert identificar_instituicao("UFBA - Universidade Federal da Bahia") == "UFBA"

    def test_if_baiano(self):
        assert identificar_instituicao("Instituto Federal de Educação, Ciência e Tecnologia Baiano") == "IF Baiano"

    def test_desconhecida(self):
        assert identificar_instituicao("Empresa X Ltda") is None


class TestTransform:
    def test_normaliza_campos(self):
        out = transform([registro()])[0]
        assert out["identificador_badepi"] == "PI001"
        assert out["titulo"] == "Titulo"
        assert out["tipo_pi"] == "Patente de invenção"
        assert out["numero_processo"] == "PI001"
        assert out["data_deposito"] == "01/01/2020"
        assert out["tem_instituicao_alvo"] is True
        assert out["instituicoes"][0]["instituicao_sigla"] == "UFBA"
        assert out["inventores"] == ["Fulano"]

    def test_sem_instituicao_alvo(self):
        out = transform([registro(instituicao="Empresa X Ltda")])[0]
        assert out["tem_instituicao_alvo"] is False
        assert out["instituicoes"] == []

    def test_lista_vazia(self):
        assert transform([]) == []


class TestValidate:
    def test_valido(self):
        valid, invalid = validate(transform([registro()]))
        assert len(valid) == 1
        assert invalid == []

    def test_sem_instituicao_rejeitado(self):
        valid, invalid = validate(transform([registro(instituicao="Empresa X Ltda")]))
        assert valid == []
        assert len(invalid) == 1

    def test_identificador_ausente(self):
        r = registro(no_pedido="")
        valid, invalid = validate(transform([r]))
        assert valid == []

    def test_duplicado(self):
        rows = transform([registro(), registro()])
        valid, invalid = validate(rows)
        assert len(valid) == 1
        assert len(invalid) == 1
