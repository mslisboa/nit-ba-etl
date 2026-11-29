"""Testes unitários da transformação de pesquisadores (dados sintéticos)."""

from __future__ import annotations

import pytest

from transform.pesquisador import transform, validate


def registro(
    nome="Pesquisador Sintetico",
    id_simcc="uuid-1",
    lattes="123",
    orcid="0000-0000",
    inst_acronym="UFBA",
    inst_nome="Universidade Federal da Bahia",
):
    return {
        "id": id_simcc,
        "name": nome,
        "lattes_id": lattes,
        "orcid": orcid,
        "institution": {
            "acronym": inst_acronym,
            "name": inst_nome,
            "city": "Salvador",
            "identity_territory": "Metropolitano de Salvador",
        },
        "area": "AREA",
        "city": "Salvador",
    }


class TestTransform:
    def test_normaliza_campos(self):
        out = transform([registro()])[0]
        assert out["pesquisador_nome"] == "Pesquisador Sintetico"
        assert out["id_simcc"] == "uuid-1"
        assert out["id_lattes"] == "123"
        assert out["orcid"] == "0000-0000"
        assert out["instituicao_sigla"] == "UFBA"
        assert out["cidade"] == "Salvador"

    def test_sigla_simcc_mapeada(self):
        out = transform([registro(inst_acronym="SENAI CIMATEC")])[0]
        assert out["instituicao_sigla"] == "SENAI/CIMATEC"

    def test_sem_instituicao(self):
        row = registro()
        row["institution"] = None
        out = transform([row])[0]
        assert out["instituicao_sigla"] == ""
        assert out["instituicao_nome"] == ""

    def test_lista_vazia(self):
        assert transform([]) == []


class TestValidate:
    def test_registro_valido(self):
        valid, invalid = validate(transform([registro()]))
        assert len(valid) == 1
        assert invalid == []

    def test_nome_ausente(self):
        valid, invalid = validate(transform([registro(nome="")]))
        assert valid == []

    def test_id_ausente(self):
        valid, invalid = validate(transform([registro(id_simcc="")]))
        assert valid == []

    def test_instituicao_fora_escopo(self):
        valid, invalid = validate(transform([registro(inst_acronym="IFBA")]))
        assert valid == []
        assert len(invalid) == 1

    def test_pesquisador_sem_instituicao_valido(self):
        row = registro()
        row["institution"] = None
        valid, invalid = validate(transform([row]))
        assert len(valid) == 1

    def test_duplicado(self):
        rows = transform([registro(), registro()])
        valid, invalid = validate(rows)
        assert len(valid) == 1
        assert len(invalid) == 1
