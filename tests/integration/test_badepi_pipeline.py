"""Testes de integração: pipeline 'badepi' (PI) ponta a ponta."""

from __future__ import annotations

from pathlib import Path

import pytest

from common.database import connect
from load.staging import setup_staging
from pipelines.badepi import run as run_badepi

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db(integration_dsn: str):
    with connect(integration_dsn) as conn:
        setup_staging(conn)
        yield conn


def _criar_fixture(tmp_path: Path) -> Path:
    d = tmp_path / "raw" / "badepi"
    d.mkdir(parents=True)
    (d / "badepiv12_ptn_deposito.csv").write_text(
        "NO_PEDIDO;ANO;DT_DEPOSITO;NM_TITULO_PATENTE\n"
        "PI001;2020;01/01/2020;Titulo A\n"
        "PI002;2020;02/02/2020;Titulo B\n",
        encoding="latin-1",
    )
    (d / "badepiv12_ptn_depositante.csv").write_text(
        "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\n"
        "PI001;J;Universidade Federal da Bahia - UFBA\n"
        "PI002;J;Empresa X Ltda\n",
        encoding="latin-1",
    )
    (d / "badepiv12_ptn_inventor.csv").write_text(
        "NO_PEDIDO;NM_COMPLET_PFPJ\n"
        "PI001;Fulano de Tal\n",
        encoding="latin-1",
    )
    return tmp_path


def test_pipeline_badepi_ponta_a_ponta(integration_dsn: str, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ETL_DATABASE_DSN", integration_dsn)
    data_dir = _criar_fixture(tmp_path)

    summary = run_badepi(ref_period="2026-01-01", data_dir=data_dir)

    assert summary["extracted"] == 1
    assert summary["transformed"] == 1
    assert summary["loaded"] == 1
    assert summary["rejected"] == 0

    with connect(integration_dsn) as conn:
        batch = conn.execute(
            "SELECT status, records_extracted, records_loaded, records_rejected "
            "FROM staging.import_batch WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()
        assert batch is not None
        assert batch["status"] == "completed"
        assert batch["records_extracted"] == 1
        assert batch["records_loaded"] == 1
        assert batch["records_rejected"] == 0

        raw = conn.execute(
            "SELECT count(*) AS n FROM staging.raw_records WHERE batch_id = %s",
            (summary["batch_id"],),
        ).fetchone()["n"]
        assert raw == 1
