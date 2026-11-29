"""Pipeline 'badepi': Propriedade Intelectual (BADEPI/INPI).

Quarta fonte real (docs/sources.md §6). Lê os CSVs baixados manualmente
do INPI (data/raw/badepi/), para todos os tipos de ativo disponíveis,
filtra por instituições com NIT mapeado, normaliza, valida e carrega
em staging (um lote por tipo de ativo).

Carga canônica NÃO é realizada nesta fase.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from common.database import connect, transaction
from extract.badepi import extract_badepi_assets
from load.provenance import STATUS_COMPLETED, STATUS_FAILED, Batch
from load.staging import ensure_staging
from transform.propriedade_intelectual import transform, validate

logger = logging.getLogger(__name__)

SOURCE_SYSTEM = "badepi"


def _default_ref_period() -> str:
    return datetime.now(UTC).date().isoformat()


def run(ref_period: str | None = None, data_dir: Path | None = None) -> dict[str, object]:
    ref_period = ref_period or _default_ref_period()

    rows, directory, asset_types = extract_badepi_assets(data_dir)

    # Agrupa por tipo de ativo para lotes separados.
    by_asset: dict[str, list[dict]] = {}
    for r in rows:
        by_asset.setdefault(r["asset_type"], []).append(r)

    ensure_staging()

    batches: dict[str, str] = {}
    per_asset: dict[str, dict] = {}
    total_extracted = 0
    total_loaded = 0
    total_rejected = 0

    with connect() as conn:
        for asset, asset_rows in by_asset.items():
            norm = transform(asset_rows)
            valid, invalid = validate(norm)

            batch = Batch(source_system=SOURCE_SYSTEM, ref_period=ref_period)
            batch.create(conn)
            batches[asset] = batch.batch_id
            try:
                with transaction(conn):
                    for row in asset_rows:
                        batch.insert_raw(conn, json.dumps(row, ensure_ascii=False))
                    batch.update_counts(
                        conn,
                        extracted=len(asset_rows),
                        transformed=len(norm),
                        loaded=len(valid),
                        rejected=len(invalid),
                    )
                batch.finish(conn, status=STATUS_COMPLETED)
            except Exception as exc:
                batch.finish(conn, status=STATUS_FAILED, errors=str(exc))
                raise

            per_asset[asset] = {
                "batch_id": batch.batch_id,
                "extracted": len(asset_rows),
                "transformed": len(norm),
                "loaded": len(valid),
                "rejected": len(invalid),
            }
            total_extracted += len(asset_rows)
            total_loaded += len(valid)
            total_rejected += len(invalid)

    # Se não houver nenhum ativo, ainda assim registrar um lote vazio? Não.
    summary: dict[str, object] = {
        "batch_ids": batches,
        "source_system": SOURCE_SYSTEM,
        "ref_period": ref_period,
        "directory": str(directory),
        "asset_types": asset_types,
        "extracted": total_extracted,
        "transformed": total_extracted,
        "loaded": total_loaded,
        "rejected": total_rejected,
        "per_asset": per_asset,
    }
    logger.info("Pipeline 'badepi' concluído: %s", summary)
    return summary


__all__ = ["run", "SOURCE_SYSTEM"]
