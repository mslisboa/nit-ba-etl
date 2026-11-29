"""Testes de integração: pipeline 'pesquisadores' (SIMCC) ponta a ponta."""

from __future__ import annotations

import pytest

from common.database import connect
from load.staging import setup_staging
from pipelines.pesquisadores import run as run_pesquisadores

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db(integration_dsn: str):
    with connect(integration_dsn) as conn:
        setup_staging(conn)
        yield conn


def test_pipeline_pesquisadores_ponta_a_ponta(integration_dsn: str, monkeypatch):
    monkeypatch.setenv("ETL_DATABASE_DSN", integration_dsn)

    summary = run_pesquisadores(ref_period="2026-01-01")

    assert summary["extracted"] > 10000
    assert summary["rejected"] > 0
    assert summary["loaded"] == summary["extracted"] - summary["rejected"]
    assert summary["transformed"] == summary["extracted"]

    with connect(integration_dsn) as conn:
        batch = conn.execute(
            "SELECT status, records_extracted, records_loaded, records_rejected "
            "FROM staging.import_batch WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()
        assert batch is not None
        assert batch["status"] == "completed"
        assert batch["records_extracted"] == summary["extracted"]
        assert batch["records_loaded"] == summary["loaded"]
        assert batch["records_rejected"] == summary["rejected"]

        raw = conn.execute(
            "SELECT count(*) AS n FROM staging.raw_records WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()["n"]
        assert raw == summary["extracted"]
