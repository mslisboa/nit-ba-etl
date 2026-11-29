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
    # Patente
    (d / "badepiv12_ptn_deposito.csv").write_text(
        "NO_PEDIDO;ANO;DT_DEPOSITO;NM_TITULO_PATENTE\n"
        "PI001;2020;01/01/2020;Titulo Patente\n",
        encoding="latin-1",
    )
    (d / "badepiv12_ptn_depositante.csv").write_text(
        "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\n"
        "PI001;J;Universidade Federal da Bahia - UFBA\n",
        encoding="latin-1",
    )
    (d / "badepiv12_ptn_inventor.csv").write_text(
        "NO_PEDIDO;NM_COMPLET_PFPJ\n"
        "PI001;Fulano de Tal\n",
        encoding="latin-1",
    )
    # Programa de computador
    (d / "badepiv12_prg_deposito.csv").write_text(
        "NO_PEDIDO;ANO;DT_ENTRADA_INPI;NM_TITULO_PROGRAMA\n"
        "PR001;2021;02/02/2021;Titulo Programa\n",
        encoding="latin-1",
    )
    (d / "badepiv12_prg_depositante.csv").write_text(
        "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\n"
        "PR001;J;Universidade Estadual de Feira de Santana-UEFS\n",
        encoding="latin-1",
    )
    (d / "badepiv12_prg_autor.csv").write_text(
        "NO_PEDIDO;NM_COMPLET_PFPJ\n"
        "PR001;Autor X\n",
        encoding="latin-1",
    )
    # Desenho industrial
    (d / "badepiv12_di_deposito.csv").write_text(
        "NO_PEDIDO;ANO;DT_ENTRADA_INPI;DT_DEPOSITO;NM_TITULO_DI\n"
        "DI001;2022;03/03/2022;03/03/2022;Titulo Desenho\n",
        encoding="latin-1",
    )
    (d / "badepiv12_di_depositante.csv").write_text(
        "NO_PEDIDO;CD_TIPO_PFPJ;NM_COMPLET_PFPJ\n"
        "DI001;J;Universidade Federal do Sul da Bahia - UFSB\n",
        encoding="latin-1",
    )
    (d / "badepiv12_di_autor.csv").write_text(
        "NO_PEDIDO;NO_ORDEM;CD_PAIS_PFPJ\n"
        "DI001;1;BR\n",
        encoding="latin-1",
    )
    return tmp_path


def test_pipeline_badepi_ponta_a_ponta(integration_dsn: str, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ETL_DATABASE_DSN", integration_dsn)
    data_dir = _criar_fixture(tmp_path)

    summary = run_badepi(ref_period="2026-01-01", data_dir=data_dir)

    assert summary["extracted"] == 3
    assert summary["loaded"] == 3
    assert summary["rejected"] == 0

    with connect(integration_dsn) as conn:
        # três lotes (um por tipo de ativo)
        assert len(summary["batch_ids"]) == 3
        for bid in summary["batch_ids"].values():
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
