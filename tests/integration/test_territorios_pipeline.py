"""Testes de integração: pipeline territorial (SEI) de ponta a ponta.

Requerem ETL_DATABASE_DSN_TEST (PostgreSQL descartável). Sem a variável
os testes são pulados automaticamente (tests/conftest.py).

O pipeline consulta o serviço REST da SEI, portanto o teste exige
acesso à rede.
"""

from __future__ import annotations

import os

import pytest

from common.database import connect
from common.exceptions import ETLError
from load.staging import STAGING_SCHEMA, setup_staging
from pipelines.territorios import run as run_territorios

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db(integration_dsn: str):
    with connect(integration_dsn) as conn:
        setup_staging(conn)
        yield conn


def test_pipeline_territorios_ponta_a_ponta(integration_dsn: str, monkeypatch):
    monkeypatch.setenv("ETL_DATABASE_DSN", integration_dsn)

    summary = run_territorios(ref_period="2018-10-29")

    assert summary["extracted"] == 417
    assert summary["transformed"] == 417
    assert summary["loaded"] == 417
    assert summary["rejected"] == 0

    with connect(integration_dsn) as conn:
        batch = conn.execute(
            "SELECT status, records_extracted, records_loaded, records_rejected "
            "FROM staging.import_batch WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()
        assert batch is not None
        assert batch["status"] == "completed"
        assert batch["records_extracted"] == 417
        assert batch["records_loaded"] == 417
        assert batch["records_rejected"] == 0

        count = conn.execute(
            "SELECT count(*) AS n FROM staging.raw_records WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()["n"]
        assert count == 417
