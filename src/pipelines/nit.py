"""Pipeline 'nit': NITs e Instituições (DATANIT + curadoria manual).

Segunda fonte real (docs/sources.md §3). Extrai a DATANIT (filtrando
UF=BA) e o CSV curado (NITs ausentes na DATANIT), normaliza, valida e
carrega em staging com dois lotes distintos (source_system 'datanit' e
'curadoria_manual').

Carga canônica NÃO é realizada nesta fase: os contratos com o
nit-ba-backend permanecem abertos (architecture.md §6.2).

Período de referência: a DATANIT não informa período; o default é a
data de obtenção (ISO). Sobrescritível via --ref-period.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from common.database import connect, transaction
from common.exceptions import ETLError
from extract.datanit import extract_datanit
from extract.nit import extract_manual
from load.provenance import STATUS_COMPLETED, STATUS_FAILED, Batch
from load.staging import ensure_staging
from transform.nit import transform, validate

logger = logging.getLogger(__name__)

SOURCE_DATANIT = "datanit"
SOURCE_MANUAL = "curadoria_manual"


def _default_ref_period() -> str:
    return datetime.now(UTC).date().isoformat()


def run(ref_period: str | None = None) -> dict[str, object]:
    ref_period = ref_period or _default_ref_period()

    dat_rows, dat_url = extract_datanit()
    man_rows, man_path = extract_manual()

    dat_norm = transform(dat_rows)
    for r in dat_norm:
        r["fonte"] = SOURCE_DATANIT
    man_norm = transform(man_rows)
    for r in man_norm:
        r["fonte"] = SOURCE_MANUAL

    combined = dat_norm + man_norm
    valid, invalid = validate(combined)

    dat_valid = [r for r in valid if r["fonte"] == SOURCE_DATANIT]
    man_valid = [r for r in valid if r["fonte"] == SOURCE_MANUAL]
    dat_invalid = [r for r in invalid if r["fonte"] == SOURCE_DATANIT]
    man_invalid = [r for r in invalid if r["fonte"] == SOURCE_MANUAL]

    ensure_staging()

    batch_dat_id: str | None = None
    batch_man_id: str | None = None

    with connect() as conn:
        # Lote DATANIT
        batch_dat = Batch(source_system=SOURCE_DATANIT, ref_period=ref_period)
        batch_dat.create(conn)
        batch_dat_id = batch_dat.batch_id
        try:
            with transaction(conn):
                for row in dat_rows:
                    batch_dat.insert_raw(conn, json.dumps(row, ensure_ascii=False))
                batch_dat.update_counts(
                    conn,
                    extracted=len(dat_rows),
                    transformed=len(dat_norm),
                    loaded=len(dat_valid),
                    rejected=len(dat_invalid),
                )
            batch_dat.finish(conn, status=STATUS_COMPLETED)
        except Exception as exc:
            batch_dat.finish(conn, status=STATUS_FAILED, errors=str(exc))
            raise

        # Lote curadoria manual
        batch_man = Batch(source_system=SOURCE_MANUAL, ref_period=ref_period)
        batch_man.create(conn)
        batch_man_id = batch_man.batch_id
        try:
            with transaction(conn):
                for row in man_rows:
                    batch_man.insert_raw(conn, json.dumps(row, ensure_ascii=False))
                batch_man.update_counts(
                    conn,
                    extracted=len(man_rows),
                    transformed=len(man_norm),
                    loaded=len(man_valid),
                    rejected=len(man_invalid),
                )
            batch_man.finish(conn, status=STATUS_COMPLETED)
        except Exception as exc:
            batch_man.finish(conn, status=STATUS_FAILED, errors=str(exc))
            raise

    summary: dict[str, object] = {
        "batch_id_datanit": batch_dat_id,
        "batch_id_manual": batch_man_id,
        "ref_period": ref_period,
        "datanit_url": dat_url,
        "manual_file": str(man_path),
        "extracted": len(dat_rows) + len(man_rows),
        "transformed": len(combined),
        "loaded": len(valid),
        "rejected": len(invalid),
        "nits": sum(1 for r in valid if r["tem_nit"]),
        "instituicoes": len(valid),
        "datanit": {
            "extracted": len(dat_rows),
            "transformed": len(dat_norm),
            "loaded": len(dat_valid),
            "rejected": len(dat_invalid),
        },
        "manual": {
            "extracted": len(man_rows),
            "transformed": len(man_norm),
            "loaded": len(man_valid),
            "rejected": len(man_invalid),
        },
    }
    logger.info("Pipeline 'nit' concluído: %s", summary)
    return summary


__all__ = ["run", "SOURCE_DATANIT", "SOURCE_MANUAL"]
