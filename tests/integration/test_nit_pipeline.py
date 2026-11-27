"""Testes de integração: pipeline 'nit' (DATANIT + curadoria) ponta a ponta."""

from __future__ import annotations

import pytest

from common.database import connect
from load.staging import setup_staging
from pipelines.nit import run as run_nit

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db(integration_dsn: str):
    with connect(integration_dsn) as conn:
        setup_staging(conn)
        yield conn


def test_pipeline_nit_ponta_a_ponta(integration_dsn: str, monkeypatch):
    monkeypatch.setenv("ETL_DATABASE_DSN", integration_dsn)

    summary = run_nit(ref_period="2026-01-01")

    assert summary["extracted"] == 14
    assert summary["transformed"] == 14
    assert summary["loaded"] == 14
    assert summary["rejected"] == 0
    assert summary["nits"] == 12
    assert summary["instituicoes"] == 14

    assert summary["datanit"]["extracted"] == 12
    assert summary["datanit"]["loaded"] == 12
    assert summary["manual"]["extracted"] == 2
    assert summary["manual"]["loaded"] == 2

    with connect(integration_dsn) as conn:
        for bid in (summary["batch_id_datanit"], summary["batch_id_manual"]):
            batch = conn.execute(
                "SELECT status, records_extracted, records_loaded, records_rejected "
                "FROM staging.import_batch WHERE batch_id = %s",
                (bid,),
            ).fetchone()
            assert batch is not None
            assert batch["status"] == "completed"
            raw = conn.execute(
                "SELECT count(*) AS n FROM staging.raw_records WHERE batch_id = %s",
                (bid,),
            ).fetchone()["n"]
            assert raw == batch["records_extracted"]
