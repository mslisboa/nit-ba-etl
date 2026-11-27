"""Testes unitários da transformação territorial (dados sintéticos).

Nenhum dado real versionado nos testes (architecture.md §12): os
códigos abaixo são sintéticos, seguindo apenas o formato oficial.
"""

from __future__ import annotations

import pytest

from transform.territorios.normalizacao import (
    EXPECTED_MUNICIPIOS,
    EXPECTED_TERRITORIOS,
    transform,
    validate,
)


def registro(
    cod_mun="2911100",
    nome="Municipio Sintetico",
    cod_ti="01",
    nome_ti="Irece Sintetico",
):
    return {
        "codigomunicipio": cod_mun,
        "nomemunicipio": nome,
        "codigoterritorioidentidade": cod_ti,
        "nometerrritorioidentidade": nome_ti,
    }


class TestTransform:
    def test_trim_de_bordas(self):
        rec = registro(nome="  Municipio  ", cod_ti=" 01 ", cod_mun=" 2911100 ")
        out = transform([rec])[0]
        assert out["nomemunicipio"] == "Municipio"
        assert out["codigoterritorioidentidade"] == "01"
        assert out["codigomunicipio"] == "2911100"

    def test_ausente_vira_vazio(self):
        rec = registro(cod_ti=None)
        out = transform([rec])[0]
        assert out["codigoterritorioidentidade"] == ""

    def test_lista_vazia(self):
        assert transform([]) == []


class TestValidate:
    def test_registro_valido(self):
        valid, invalid = validate([transform([registro()])[0]])
        assert len(valid) == 1
        assert invalid == []

    def test_campo_ausente_rejeitado(self):
        valid, invalid = validate([transform([registro(nome=None)])[0]])
        assert valid == []
        assert len(invalid) == 1

    def test_codigo_municipal_fora_do_padrao(self):
        valid, invalid = validate([transform([registro(cod_mun="3100100")])[0]])
        assert valid == []

    def test_codigo_municipal_curto(self):
        valid, invalid = validate([transform([registro(cod_mun="291110")])[0]])
        assert valid == []

    def test_codigo_ti_invalido(self):
        for cod_ti in ("1", "001", "ab"):
            valid, _invalid = validate([transform([registro(cod_ti=cod_ti)])[0]])
            assert valid == []

    def test_municipio_duplicado_rejeitado(self):
        rows = transform([registro(), registro()])
        valid, invalid = validate(rows)
        assert len(valid) == 1
        assert len(invalid) == 1

    def test_territorios_iguais_codigos_diferentes_de_formato(self):
        # Mesmo TI repetido em vários municípios é válido (27 TI -> N municípios).
        rows = transform(
            [
                registro(cod_mun="2911100", cod_ti="01"),
                registro(cod_mun="2911408", cod_ti="01"),
            ]
        )
        valid, invalid = validate(rows)
        assert len(valid) == 2
        assert invalid == []

    def test_constantes_do_universo_documentado(self):
        # Universo verificado na inspeção da fonte (417 municípios, 27 TIs).
        assert EXPECTED_MUNICIPIOS == 417
        assert EXPECTED_TERRITORIOS == 27
