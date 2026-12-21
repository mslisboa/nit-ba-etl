"""Testes unitários do pipeline 'canonical' (sem banco real)."""

from __future__ import annotations

from typing import Any

import pytest

from common.exceptions import ETLError
from pipelines import canonical as pipeline


def _payloads_validos() -> dict[str, list[dict[str, Any]]]:
    return {
        "sei_geoportal": [
            {
                "codigomunicipio": "2900100",
                "nomemunicipio": "Município A",
                "codigoterritorioidentidade": "01",
                "nometerrritorioidentidade": "Território A",
            },
            {
                "codigomunicipio": "2900200",
                "nomemunicipio": "Município B",
                "codigoterritorioidentidade": "01",
                "nometerrritorioidentidade": "Território A",
            },
        ],
        "datanit": [
            {
                "Universidade": "Universidade Federal da Bahia",
                "Sigla Uinversidade": "UFBA",
                "UF": "BA",
                "Pública ou Privada": "Pública",
                "Nit (Nome)": "NIT UFBA",
                "Link": "https://nit.ufba.br/",
            }
        ],
        "curadoria_manual": [
            {
                "Universidade": "Fundação Oswaldo Cruz",
                "Sigla Universidade": "Fiocruz",
                "UF": "BA",
                "Pública ou Privada": "Pública",
                "Nit (Nome)": "NIT Fiocruz Bahia",
                "Link": "",
            }
        ],
        "simcc": [
            {
                "id": "simcc-1",
                "name": "Pesquisadora A",
                "lattes_id": "123",
                "orcid": "",
                "institution": {
                    "acronym": "UFBA",
                    "name": "Universidade Federal da Bahia",
                },
            },
            {
                "id": "simcc-fora",
                "name": "Pesquisador Fora",
                "institution": {"acronym": "OUTRA", "name": "Outra"},
            },
        ],
        "badepi": [
            {
                "asset_type": "patente",
                "deposito": {
                    "NO_PEDIDO": "PI001",
                    "NM_TITULO_PATENTE": "Título",
                    "DT_DEPOSITO": "01/01/2020",
                },
                "depositantes": [
                    {
                        "CD_TIPO_PFPJ": "J",
                        "NM_COMPLET_PFPJ": "Universidade Federal da Bahia - UFBA",
                    }
                ],
                "inventores": [{"NM_COMPLET_PFPJ": "Fulano"}],
            },
            {
                "asset_type": "patente",
                "deposito": {"NO_PEDIDO": "PI002", "DT_DEPOSITO": "01/01/2020"},
                "depositantes": [
                    {"CD_TIPO_PFPJ": "J", "NM_COMPLET_PFPJ": "Empresa Sem NIT"}
                ],
                "inventores": [],
            },
        ],
    }


class TestFetchCompletedStaging:
    def test_agrupa_payloads_e_lotes(self):
        class Cursor:
            def __init__(self, rows):
                self._rows = rows

            def fetchall(self):
                return self._rows

        class Conn:
            def __init__(self):
                self.calls = []

            def execute(self, sql, params=()):
                self.calls.append((sql, params))
                if "raw_records" in sql:
                    return Cursor(
                        [
                            {
                                "source_system": "simcc",
                                "payload": {"id": "1"},
                            },
                            {
                                "source_system": "simcc",
                                "payload": '{"id": "2"}',
                            },
                            {
                                "source_system": "badepi",
                                "payload": {"asset_type": "patente"},
                            },
                        ]
                    )
                return Cursor(
                    [{"source_system": "badepi", "lotes": 4}]
                )

        conn = Conn()
        payloads, lotes = pipeline.fetch_completed_staging(conn)

        assert payloads["simcc"] == [{"id": "1"}, {"id": "2"}]
        assert payloads["badepi"] == [{"asset_type": "patente"}]
        assert lotes == {"badepi": 4}
        assert all(params == ("completed",) for _, params in conn.calls)


class TestValidateRequiredSources:
    def test_todas_presentes_passa(self):
        pipeline.validate_required_sources(_payloads_validos())

    def test_fonte_ausente_falha(self):
        payloads = _payloads_validos()
        payloads["badepi"] = []
        with pytest.raises(ETLError, match="badepi"):
            pipeline.validate_required_sources(payloads)


class TestPrepareRecords:
    def test_reaproveita_transforms_e_validacoes(self):
        prepared = pipeline.prepare_records(_payloads_validos())

        assert len(prepared.territorios) == 2
        assert prepared.territorios[0]["codigoterritorioidentidade"] == "01"

        assert len(prepared.nit_instituicoes) == 2
        assert {r["instituicao_sigla"] for r in prepared.nit_instituicoes} == {
            "UFBA",
            "Fiocruz",
        }
        assert {r["fonte"] for r in prepared.nit_instituicoes} == {
            "datanit",
            "curadoria_manual",
        }
        assert sum(1 for r in prepared.nit_instituicoes if r["tem_nit"]) == 2

        assert len(prepared.pesquisadores) == 1
        assert prepared.pesquisadores[0]["id_simcc"] == "simcc-1"

        assert len(prepared.pis) == 1
        assert prepared.pis[0]["identificador_badepi"] == "PI001"
        assert prepared.pis[0]["data_deposito"] == "01/01/2020"

        assert prepared.rejeitados == {
            "territorios": 0,
            "nit_instituicoes": 0,
            "pesquisadores": 1,
            "pis": 1,
        }

    def test_sem_registros_validos_falha(self):
        payloads = {
            "sei_geoportal": [
                {
                    "codigomunicipio": "invalido",
                    "nomemunicipio": "X",
                    "codigoterritorioidentidade": "01",
                    "nometerrritorioidentidade": "Y",
                }
            ],
            "datanit": [],
            "curadoria_manual": [],
            "simcc": [],
            "badepi": [],
        }
        with pytest.raises(ETLError, match="Nenhum registro válido"):
            pipeline.prepare_records(payloads)


class TestRun:
    def test_orquestra_carga_com_listas_preparadas(self, monkeypatch):
        class DummyConn:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        prepared = pipeline.PreparedRecords(
            territorios=[{"codigomunicipio": "2900100"}],
            nit_instituicoes=[{"nit_nome": "NIT", "tem_nit": True}],
            pesquisadores=[{"id_simcc": "1"}],
            pis=[{"identificador_badepi": "PI001"}],
            rejeitados={"territorios": 0, "nit_instituicoes": 0,
                        "pesquisadores": 0, "pis": 0},
        )
        payloads = {s: [{"x": 1}] for s in pipeline.REQUIRED_SOURCES}
        chamadas: list[dict[str, Any]] = []

        class FakeLoader:
            def __init__(self, conn):
                self.conn = conn

            def carregar_tudo(self, **kwargs):
                chamadas.append(kwargs)
                return {"territorios": 1}

        monkeypatch.setattr(pipeline, "connect", lambda: DummyConn())
        monkeypatch.setattr(
            pipeline,
            "fetch_completed_staging",
            lambda conn: (payloads, {"sei_geoportal": 1}),
        )
        monkeypatch.setattr(
            pipeline, "prepare_records", lambda p: prepared
        )
        monkeypatch.setattr(pipeline, "CanonicalLoader", FakeLoader)

        summary = pipeline.run()

        assert len(chamadas) == 1
        kwargs = chamadas[0]
        assert kwargs["registros_territorios"] is prepared.territorios
        assert kwargs["registros_municipios"] is prepared.territorios
        assert kwargs["registros_instituicoes"] is prepared.nit_instituicoes
        assert kwargs["registros_nits"] is prepared.nit_instituicoes
        assert kwargs["registros_pesquisadores"] is prepared.pesquisadores
        assert kwargs["registros_pis"] is prepared.pis
        assert summary["source_system"] == "canonical"
        assert summary["preparados"]["nits"] == 1
        assert summary["canonical"] == {"territorios": 1}
