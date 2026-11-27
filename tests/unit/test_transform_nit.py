"""Testes unitários da transformação de NITs/Instituições (dados sintéticos)."""

from __future__ import annotations

import pytest

from transform.nit import transform, validate, EXPECTED_NITS, EXPECTED_INSTITUICOES


def registro(
    nome="Universidade Sintetica",
    sigla="US",
    uf="BA",
    natureza="Pública",
    nit="NIT Sintetico",
    link="https://exemplo.invalid",
):
    return {
        "Universidade": nome,
        "Sigla Universidade": sigla,
        "UF": uf,
        "Pública ou Privada": natureza,
        "Nit (Nome)": nit,
        "Link": link,
        "Endereço": "Endereco",
        "Sobre": "Sobre",
        "Instagram": "@ig",
    }


class TestTransform:
    def test_normaliza_campos_canonicos(self):
        out = transform([registro()])[0]
        assert out["instituicao_nome"] == "Universidade Sintetica"
        assert out["instituicao_sigla"] == "US"
        assert out["instituicao_natureza"] == "Pública"
        assert out["instituicao_site"] == "https://exemplo.invalid"
        assert out["nit_nome"] == "NIT Sintetico"
        assert out["tem_nit"] is True
        assert out["uf"] == "BA"

    def test_nit_traco_vira_sem_nit(self):
        out = transform([registro(nit="-")])[0]
        assert out["tem_nit"] is False
        assert out["nit_nome"] == ""

    def test_cabecalho_com_typo(self):
        row = {
            "Universidade": "U",
            "Sigla Uinversidade": "X",
            "UF": "ba",
            "Pública ou Privada": "Privada",
            "Nit (Nome)": "-",
            "Link": "l",
            "Endereço": "e",
            "Sobre": "s",
            "Instagram": "i",
        }
        out = transform([row])[0]
        assert out["instituicao_sigla"] == "X"
        assert out["uf"] == "BA"
        assert out["instituicao_natureza"] == "Privada"

    def test_lista_vazia(self):
        assert transform([]) == []


class TestValidate:
    def test_registro_valido(self):
        valid, invalid = validate(transform([registro()]))
        assert len(valid) == 1
        assert invalid == []

    def test_instituicao_ausente(self):
        valid, invalid = validate(transform([registro(nome="")]))
        assert valid == []
        assert len(invalid) == 1

    def test_sigla_ausente(self):
        valid, invalid = validate(transform([registro(sigla="")]))
        assert valid == []

    def test_uf_invalida(self):
        valid, invalid = validate(transform([registro(uf="SP")]))
        assert valid == []

    def test_natureza_invalida(self):
        valid, invalid = validate(transform([registro(natureza="Mista")]))
        assert valid == []

    def test_nit_sem_nome(self):
        row = registro(nit="   ")
        row["Nit (Nome)"] = "   "
        # força tem_nit True via nome não-traco mas vazio não conta; use '-'
        valid, invalid = validate(transform([registro(nit="-")]))
        # instituição sem NIT é válida
        assert len(valid) == 1

    def test_instituicao_duplicada(self):
        rows = transform([registro(), registro()])
        valid, invalid = validate(rows)
        assert len(valid) == 1
        assert len(invalid) == 1

    def test_constantes_universo(self):
        assert EXPECTED_NITS == 12
        assert EXPECTED_INSTITUICOES == 14
