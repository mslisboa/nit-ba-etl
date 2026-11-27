"""Pipeline 'territorios': municípios e Territórios de Identidade (SEI).

Primeiro pipeline com fonte real (docs/sources.md §8 — decisão de
usar o Geoportal da SEI no lugar do Observatório/SIMCC como fonte
primária territorial).

Fluxo (architecture.md §5):

    extract   -> serviço REST da SEI (SOC_GERAL_MUNICIPIO)
    transform -> normalização leve dos campos de referência
    validate  -> padrão do código IBGE/BA, duplicidades, universo
    load      -> staging.raw_records (payload bruto) + procedência

Carga canônica NÃO é realizada nesta fase: os contratos com o
nit-ba-backend permanecem abertos (architecture.md §6.2). O registro
bruto é preservado por lote; a transformação define a contagem de
carregados/rejeitados para o lote (§9).

Período de referência: 2018-10-29 (base SOC_GERAL_MUNICIPIO_2018_ATU_
2018_10_29); pode ser sobrescrito via --ref-period.
"""

from __future__ import annotations

import json
import logging

from common.database import connect, transaction
from extract.territorios.sei import extract_municipios_tis, get_layer_url
from load.provenance import STATUS_COMPLETED, STATUS_FAILED, Batch
from load.staging import ensure_staging
from transform.territorios.normalizacao import transform, validate

logger = logging.getLogger(__name__)

SOURCE_SYSTEM = "sei_geoportal"
REF_PERIOD_DEFAULT = "2018-10-29"


def run(ref_period: str | None = None) -> dict[str, object]:
    """Executa o pipeline territorial de ponta a ponta.

    Falha de extração ou de carga encerra o lote como 'failed' com os
    erros persistidos e reverte a carga da transação (§10).
    """
    ref_period = ref_period or REF_PERIOD_DEFAULT
    layer_url = get_layer_url()

    originals, _url = extract_municipios_tis(layer_url)
    normalized = transform(originals)
    valid, invalid = validate(normalized)

    ensure_staging()

    with connect() as conn:
        batch = Batch(source_system=SOURCE_SYSTEM, ref_period=ref_period)
        batch.create(conn)
        try:
            with transaction(conn):
                for record in originals:
                    batch.insert_raw(conn, json.dumps(record, ensure_ascii=False))
                batch.update_counts(
                    conn,
                    extracted=len(originals),
                    transformed=len(normalized),
                    loaded=len(valid),
                    rejected=len(invalid),
                )
            batch.finish(conn, status=STATUS_COMPLETED)
        except Exception as exc:
            batch.finish(conn, status=STATUS_FAILED, errors=str(exc))
            raise

    summary: dict[str, object] = {
        "batch_id": batch.batch_id,
        "source_system": SOURCE_SYSTEM,
        "ref_period": ref_period,
        "layer_url": layer_url,
        "extracted": len(originals),
        "transformed": len(normalized),
        "loaded": len(valid),
        "rejected": len(invalid),
    }
    logger.info("Pipeline 'territorios' concluído: %s", summary)
    return summary


__all__ = ["run", "SOURCE_SYSTEM", "REF_PERIOD_DEFAULT"]
