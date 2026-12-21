"""Testes unitários para a carga canônica (sem banco real).

Usa uma conexão fake com fila de retornos, simulando psycopg com dict_row.
"""

from __future__ import annotations

from collections import deque
from datetime import date
from typing import Any

import pytest

from load.canonical import CanonicalLoader


class FakeCursor:
    def __init__(self, rows: deque[dict[str, Any] | None]) -> None:
        self._rows = rows
        self._called_with: list[tuple[str, tuple[Any, ...]]] = []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> "FakeCursor":
        self._called_with.append((sql, params))
        return self

    def fetchone(self) -> dict[str, Any] | None:
        if not self._rows:
            return None
        return self._rows.popleft()

    def fetchall(self) -> list[dict[str, Any]]:
        rows = list(self._rows)
        self._rows.clear()
        return rows


class FakeConnection:
    """Simula psycopg.Connection com fila de retornos."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.committed = False
        self.rolled_back = False
        self._rows: deque[dict[str, Any] | None] = deque()

    def queue(self, row: dict[str, Any] | None) -> None:
        self._rows.append(row)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> FakeCursor:
        self.calls.append((sql, params))
        return FakeCursor(self._rows)

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


class TestUpsertTerritorioIdentidade:
    def test_insere_novo(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)   # SELECT vazio
        conn.queue({"id": 1})  # INSERT retorna 1
        novo_id = loader.upsert_territorio_identidade(
            {"nome": "Irecê", "codigo": "01"}
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO territorio_identidade" in sql
        assert params == ("Irecê", "01")

    def test_retorna_existente(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue({"id": 1})  # SELECT já retorna existente
        id2 = loader.upsert_territorio_identidade(
            {"nome": "Irecê", "codigo": "01"}
        )
        assert id2 == 1
        inserts = [c for c in conn.calls if "INSERT" in c[0]]
        assert inserts == []

    def test_sem_codigo_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_territorio_identidade({"nome": "Irecê", "codigo": None})


class TestUpsertMunicipio:
    def test_insere_novo(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        novo_id = loader.upsert_municipio(
            {"codigo_ibge": "2900100", "nome": "Salvador"},
            id_territorio=5,
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO municipio" in sql
        assert params == ("2900100", "Salvador", 5)

    def test_sem_id_territorio_aceita_null(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        loader.upsert_municipio(
            {"codigo_ibge": "2900100", "nome": "Salvador"},
            id_territorio=None,
        )
        sql, params = conn.calls[-1]
        assert params == ("2900100", "Salvador", None)


class TestUpsertInstituicao:
    def test_insere_por_sigla(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)   # SELECT sigla vazio
        conn.queue(None)   # SELECT nome + sigla IS NULL vazio
        conn.queue({"id": 1})  # INSERT retorna 1
        novo_id = loader.upsert_instituicao(
            {
                "nome": "Universidade Federal da Bahia",
                "sigla": "UFBA",
                "tipo": "Universidade",
                "natureza": "Pública",
                "site": "https://ufba.br",
            }
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO instituicao" in sql
        assert params == (
            "Universidade Federal da Bahia",
            "UFBA",
            "Universidade",
            "Pública",
            "https://ufba.br",
        )

    def test_retorna_por_sigla_existente(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue({"id": 1})
        id2 = loader.upsert_instituicao(
            {"nome": "UFBA", "sigla": "UFBA", "tipo": None, "natureza": None, "site": None}
        )
        assert id2 == 1
        inserts = [c for c in conn.calls if "INSERT" in c[0]]
        assert inserts == []

    def test_sem_nome_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_instituicao(
                {"nome": None, "sigla": "X", "tipo": None, "natureza": None, "site": None}
            )


class TestUpsertNIT:
    def test_insere_com_instituicao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        novo_id = loader.upsert_nit(
            {
                "nome": "NIT UFBA",
                "sigla": None,
                "site": "https://nit.ufba.br/",
                "email": None,
                "situacao": None,
            },
            id_instituicao=10,
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO nit" in sql
        assert params == (10, "NIT UFBA", None, "https://nit.ufba.br/", None, None)

    def test_sem_nome_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_nit(
                {"nome": None, "sigla": None, "site": None, "email": None, "situacao": None},
                id_instituicao=10,
            )


class TestUpsertPesquisador:
    def test_insere_com_simcc(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        novo_id = loader.upsert_pesquisador(
            {
                "nome": "Pesquisador A",
                "id_simcc": "simcc-123",
                "id_lattes": None,
                "orcid": None,
            }
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO pesquisador" in sql
        assert params == ("Pesquisador A", "simcc-123", None, None)

    def test_retorna_por_simcc_existente(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue({"id": 1})
        id2 = loader.upsert_pesquisador(
            {"nome": "Pesquisador A", "id_simcc": "simcc-123", "id_lattes": None, "orcid": None}
        )
        assert id2 == 1
        inserts = [c for c in conn.calls if "INSERT" in c[0]]
        assert inserts == []

    def test_sem_nome_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_pesquisador(
                {"nome": None, "id_simcc": "x", "id_lattes": None, "orcid": None}
            )


class TestUpsertPropriedadeIntelectual:
    def test_insere_nova(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        novo_id = loader.upsert_propriedade_intelectual(
            {
                "identificador_badepi": "PI001",
                "titulo": "Minha Invenção",
                "tipo_pi": "Patente de invenção",
                "numero_processo": "1234567",
                "data_deposito": "2020-01-01",
                "data_publicacao": None,
                "situacao": "Deferida",
                "data_atualizacao_fonte": None,
            }
        )
        assert novo_id == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO propriedade_intelectual" in sql
        assert params == (
            "PI001",
            "Minha Invenção",
            "Patente de invenção",
            "1234567",
            date(2020, 1, 1),
            None,
            "Deferida",
            None,
        )

    def test_retorna_existente(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue({"id": 1})
        id2 = loader.upsert_propriedade_intelectual(
            {
                "identificador_badepi": "PI001",
                "titulo": "T",
                "tipo_pi": "Patente de invenção",
                "numero_processo": None,
                "data_deposito": None,
                "data_publicacao": None,
                "situacao": None,
                "data_atualizacao_fonte": None,
            }
        )
        assert id2 == 1
        inserts = [c for c in conn.calls if "INSERT" in c[0]]
        assert inserts == []

    def test_sem_identificador_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_propriedade_intelectual(
                {
                    "identificador_badepi": None,
                    "titulo": "T",
                    "tipo_pi": "Patente de invenção",
                    "numero_processo": None,
                    "data_deposito": None,
                    "data_publicacao": None,
                    "situacao": None,
                    "data_atualizacao_fonte": None,
                }
            )


class TestUpsertPIInstituicao:
    def test_insere_relacao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_pi_instituicao(id_pi=1, id_instituicao=2, papel="depositante")
        sql, params = conn.calls[-1]
        assert "INSERT INTO pi_instituicao" in sql
        assert params == (1, 2, "depositante")

    def test_papel_padrao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_pi_instituicao(id_pi=1, id_instituicao=2, papel=None)
        sql, params = conn.calls[-1]
        assert params == (1, 2, "titular")


class TestUpsertPIPesquisador:
    def test_insere_com_pesquisador(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_pi_pesquisador(
            id_pi=1, nome_inventor="Fulano", id_pesquisador=5, papel="inventor", ordem=1
        )
        sql, params = conn.calls[-1]
        assert "INSERT INTO pi_pesquisador" in sql
        assert params == (1, 5, "Fulano", "inventor", 1)

    def test_insere_sem_pesquisador(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_pi_pesquisador(
            id_pi=1, nome_inventor="Fulano", id_pesquisador=None, papel=None, ordem=None
        )
        sql, params = conn.calls[-1]
        assert params == (1, None, "Fulano", None, None)

    def test_sem_nome_inventor_rejeita(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        with pytest.raises(Exception):
            loader.upsert_pi_pesquisador(
                id_pi=1, nome_inventor="", id_pesquisador=None, papel=None, ordem=None
            )


class TestUpsertInstituicaoMunicipio:
    def test_insere_relacao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_instituicao_municipio(id_instituicao=1, id_municipio=2)
        sql, params = conn.calls[-1]
        assert "INSERT INTO instituicao_municipio" in sql
        assert params == (1, 2, "SEDE")


class TestUpsertNITPropriedadeIntelectual:
    def test_insere_candidato(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_nit_propriedade_intelectual(
            id_nit=1, id_pi=2, metodo_identificacao="VINCULO_INSTITUICAO"
        )
        sql, params = conn.calls[-1]
        assert "INSERT INTO nit_propriedade_intelectual" in sql
        assert params == (1, 2, "PENDENTE", "VINCULO_INSTITUICAO")

    def test_metodo_padrao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        loader.upsert_nit_propriedade_intelectual(id_nit=1, id_pi=2)
        sql, params = conn.calls[-1]
        assert params == (1, 2, "PENDENTE", "VINCULO_INSTITUICAO")


class TestLoadTerritorios:
    def test_mapeamento_codigo_para_id(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)  # SELECT vazio território 1
        conn.queue({"id": 1})  # INSERT território 1
        conn.queue(None)  # SELECT vazio território 2
        conn.queue({"id": 2})  # INSERT território 2
        registros = [
            {"nometerrritorioidentidade": "Irecê", "codigoterritorioidentidade": "01"},
            {"nometerrritorioidentidade": "Velho Chico", "codigoterritorioidentidade": "02"},
        ]
        mapa = loader.load_territorios(registros)
        assert mapa == {"01": 1, "02": 2}

    def test_ignora_sem_codigo(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        registros = [
            {"nometerrritorioidentidade": "X", "codigoterritorioidentidade": None},
        ]
        mapa = loader.load_territorios(registros)
        assert mapa == {}


class TestLoadMunicipios:
    def test_mapeamento_codigo_ibge_para_id(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)  # SELECT vazio município
        conn.queue({"id": 1})  # INSERT município
        registros = [
            {
                "codigomunicipio": "2900100",
                "nomemunicipio": "Salvador",
                "codigoterritorioidentidade": "01",
            },
        ]
        mapa_territorios = {"01": 10}
        mapa = loader.load_municipios(registros, mapa_territorios)
        assert mapa == {"2900100": 1}

    def test_id_territorio_none_quando_nao_mapeado(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        registros = [
            {
                "codigomunicipio": "2900100",
                "nomemunicipio": "Salvador",
                "codigoterritorioidentidade": "99",
            },
        ]
        mapa_territorios = {"01": 10}
        loader.load_municipios(registros, mapa_territorios)
        sql, params = conn.calls[-1]
        assert params == ("2900100", "Salvador", None)


class TestLoadNITs:
    def test_mapeamento_e_sem_instituicao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)  # SELECT vazio NIT
        conn.queue({"id": 1})  # INSERT NIT
        registros = [
            {
                "nit_nome": "NIT A",
                "instituicao_sigla": "UFBA",
                "nit_sigla": None,
                "nit_site": None,
                "nit_email": None,
                "nit_situacao": None,
            },
            {
                "nit_nome": None,
                "instituicao_sigla": "X",
                "nit_sigla": None,
                "nit_site": None,
                "nit_email": None,
                "nit_situacao": None,
            },
        ]
        mapa_instituicoes = {"UFBA": 5}
        mapa = loader.load_nits(registros, mapa_instituicoes)
        assert mapa == {("UFBA", "NIT A"): 1}


class TestNormalizacaoCanonica:
    def test_pesquisador_strings_vazias_viram_null(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)  # SELECT id_simcc não encontra
        conn.queue({"id": 1})  # INSERT
        loader.upsert_pesquisador(
            {
                "nome": "Pesquisador A",
                "id_simcc": "simcc-1",
                "id_lattes": "",
                "orcid": "   ",
            }
        )
        sql, params = conn.calls[-1]
        assert "INSERT INTO pesquisador" in sql
        assert params == ("Pesquisador A", "simcc-1", None, None)

    def test_pi_data_badepi_dd_mm_aaaa(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        loader.upsert_propriedade_intelectual(
            {
                "identificador_badepi": "PI001",
                "titulo": "T",
                "tipo_pi": "Patente de invenção",
                "numero_processo": "",
                "data_deposito": "01/01/2020",
                "data_publicacao": "",
                "situacao": "",
                "data_atualizacao_fonte": None,
            }
        )
        _, params = conn.calls[-1]
        assert params == (
            "PI001",
            "T",
            "Patente de invenção",
            None,
            date(2020, 1, 1),
            None,
            None,
            None,
        )

    def test_pi_data_badepi_timestamp(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        conn.queue({"id": 1})
        loader.upsert_propriedade_intelectual(
            {
                "identificador_badepi": "PI002",
                "titulo": "T",
                "tipo_pi": "Patente de invenção",
                "numero_processo": None,
                "data_deposito": "2012-05-31 00:00:00.000",
                "data_publicacao": None,
                "situacao": None,
                "data_atualizacao_fonte": None,
            }
        )
        _, params = conn.calls[-1]
        assert params[4] == date(2012, 5, 31)

    def test_pi_data_invalida_falha(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        with pytest.raises(Exception):
            loader.upsert_propriedade_intelectual(
                {
                    "identificador_badepi": "PI001",
                    "titulo": "T",
                    "tipo_pi": "Patente de invenção",
                    "data_deposito": "data-invalida",
                }
            )

    def test_nit_busca_por_instituicao(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue({"id": 7})
        id_nit = loader.upsert_nit(
            {"nome": "NIT A", "sigla": "A", "site": "", "email": "", "situacao": ""},
            id_instituicao=5,
        )
        assert id_nit == 7
        sql, params = conn.calls[-1]
        assert "WHERE id_instituicao = %s" in sql
        assert "nome" not in sql
        assert params == (5,)

    def test_pi_pesquisadores_id_pesquisador_sempre_null(self):
        conn = FakeConnection()
        loader = CanonicalLoader(conn)
        conn.queue(None)
        count = loader.load_pi_pesquisadores(
            [
                {
                    "identificador_badepi": "PI001",
                    "inventores": ["Fulano"],
                }
            ],
            mapa_pis={"PI001": 3},
        )
        assert count == 1
        sql, params = conn.calls[-1]
        assert "INSERT INTO pi_pesquisador" in sql
        assert params == (3, None, "Fulano", None, None)
