"""Pipeline 'badepi': Propriedade Intelectual (BADEPI/INPI) — Patentes.

Quarta fonte real (docs/sources.md §6). Lê os CSVs baixados manualmente
do INPI (data/raw/badepi/), filtra por instituições com NIT mapeado,
normaliza, valida e carrega em staging.

Carga canônica NÃO é realizada nesta fase.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from common.database import connect, transaction
from extract.badepi import extract_badepi_patentes
from load.provenance import STATUS_COMPLETED, STATUS_FAILED, Batch
from load.staging import ensure_staging
from transform.propriedade_intelectual import transform, validate

logger = logging.getLogger(__name__)

SOURCE_SYSTEM = "badepi"


def _default_ref_period() -> str:
    return datetime.now(UTC).date().isoformat()


def run(ref_period: str | None = None, data_dir: Path | None = None) -> dict[str, object]:
    ref_period = ref_period or _default_ref_period()

    rows, directory = extract_badepi_patentes(data_dir)
    normalized = transform(rows)
    valid, invalid = validate(normalized)

    ensure_staging()

    with connect() as conn:
        batch = Batch(source_system=SOURCE_SYSTEM, ref_period=ref_period)
        batch.create(conn)
        try:
            with transaction(conn):
                for row in rows:
                    batch.insert_raw(conn, json.dumps(row, ensure_ascii=False))
                batch.update_counts(
                    conn,
                    extracted=len(rows),
                    transformed=len(normalized),
                    loaded=len(valid),
                    rejected=len(invalid),
                )
            batch.finish(conn, status=STATUS_COMPLETED)
        except Exception as exc:
            batch.finish(conn, status=STATUS_FAILED, errors=str(exc))
            raise

    summary = {
        "batch_id": batch.batch_id,
        "source_system": SOURCE_SYSTEM,
        "ref_period": ref_period,
        "directory": str(directory),
        "extracted": len(rows),
        "transformed": len(normalized),
        "loaded": len(valid),
        "rejected": len(invalid),
        "pis": len(valid),
    }
    logger.info("Pipeline 'badepi' concluído: %s", summary)
    return summary


__all__ = ["run", "SOURCE_SYSTEM"]
