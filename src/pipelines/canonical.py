"""Pipeline 'canonical': carga das tabelas canônicas a partir do staging.

Lê apenas lotes concluídos (`staging.import_batch.status = 'completed'`),
reaplica as transformações e validações existentes sobre os payloads
brutos preservados e executa a carga canônica completa em uma única
transação via `CanonicalLoader`.

Decisões do MVP refletidas aqui:
- `pi_pesquisador.id_pesquisador` permanece NULL (sem correspondência
  por nome);
- `instituicao_municipio` não é carregada (sem evidência municipal
  estruturada nas fontes atuais);
- candidatos NIT-PI são criados apenas por vínculo institucional.

Não há criação de lote em `staging`: a procedência da carga canônica
é a dos lotes concluídos consumidos. A carga é idempotente — reexecutar
o pipeline não duplica registros no schema canônico.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from psycopg import Connection

from common.database import connect
from common.exceptions import ETLError
from load.canonical import CanonicalLoader
from load.provenance import STATUS_COMPLETED
from transform.nit import transform as transform_nit
from transform.nit import validate as validate_nit
from transform.pesquisador import transform as transform_pesquisadores
from transform.pesquisador import validate as validate_pesquisadores
from transform.propriedade_intelectual import transform as transform_pis
from transform.propriedade_intelectual import validate as validate_pis
from transform.territorios.normalizacao import (
    transform as transform_territorios,
)
from transform.territorios.normalizacao import (
    validate as validate_territorios,
)

logger = logging.getLogger(__name__)

SOURCE_TERRITORIOS = "sei_geoportal"
SOURCE_DATANIT = "datanit"
SOURCE_MANUAL = "curadoria_manual"
SOURCE_SIMCC = "simcc"
SOURCE_BADEPI = "badepi"

REQUIRED_SOURCES = (
    SOURCE_TERRITORIOS,
    SOURCE_DATANIT,
    SOURCE_MANUAL,
    SOURCE_SIMCC,
    SOURCE_BADEPI,
)


@dataclass(frozen=True)
class PreparedRecords:
    """Registros normalizados e validados prontos para a carga canônica."""

    territorios: list[dict[str, Any]]
    nit_instituicoes: list[dict[str, Any]]
    pesquisadores: list[dict[str, Any]]
    pis: list[dict[str, Any]]
    rejeitados: dict[str, int]


def _decode_payload(payload: Any) -> dict[str, Any]:
    """Garante que o payload JSONB chegue como dict."""
    if isinstance(payload, str):
        return json.loads(payload)
    if isinstance(payload, dict):
        return payload
    raise ETLError(f"Payload de staging em formato inválido: {type(payload)!r}")


def fetch_completed_staging(
    conn: Connection,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    """Lê os payloads de lotes concluídos, agrupados por source_system.

    Retorna também a quantidade de lotes concluídos por fonte. Lotes
    `running` ou `failed` são ignorados.
    """
    rows = conn.execute(
        "SELECT r.source_system, r.payload "
        "FROM staging.raw_records r "
        "JOIN staging.import_batch b ON b.batch_id = r.batch_id "
        "WHERE b.status = %s "
        "ORDER BY r.id",
        (STATUS_COMPLETED,),
    ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["source_system"]].append(_decode_payload(row["payload"]))

    batch_rows = conn.execute(
        "SELECT source_system, count(*) AS lotes "
        "FROM staging.import_batch "
        "WHERE status = %s "
        "GROUP BY source_system "
        "ORDER BY source_system",
        (STATUS_COMPLETED,),
    ).fetchall()
    lotes = {row["source_system"]: int(row["lotes"]) for row in batch_rows}

    return dict(grouped), lotes


def validate_required_sources(
    payloads: dict[str, list[dict[str, Any]]],
) -> None:
    """Exige que todas as fontes necessárias tenham registros concluídos."""
    missing = [
        source
        for source in REQUIRED_SOURCES
        if not payloads.get(source)
    ]
    if missing:
        raise ETLError(
            "Staging sem registros em lotes concluídos para: "
            + ", ".join(missing)
        )


def prepare_records(
    payloads: dict[str, list[dict[str, Any]]],
) -> PreparedRecords:
    """Reaplica transformação e validação sobre os payloads do staging."""
    territorios_norm = transform_territorios(
        payloads.get(SOURCE_TERRITORIOS, [])
    )
    territorios, territorios_inv = validate_territorios(territorios_norm)

    datanit_norm = transform_nit(payloads.get(SOURCE_DATANIT, []))
    for record in datanit_norm:
        record["fonte"] = SOURCE_DATANIT
    manual_norm = transform_nit(payloads.get(SOURCE_MANUAL, []))
    for record in manual_norm:
        record["fonte"] = SOURCE_MANUAL
    nit_instituicoes, nit_instituicoes_inv = validate_nit(
        datanit_norm + manual_norm
    )

    pesquisadores_norm = transform_pesquisadores(
        payloads.get(SOURCE_SIMCC, [])
    )
    pesquisadores, pesquisadores_inv = validate_pesquisadores(
        pesquisadores_norm
    )

    pis_norm = transform_pis(payloads.get(SOURCE_BADEPI, []))
    pis, pis_inv = validate_pis(pis_norm)

    prepared = PreparedRecords(
        territorios=territorios,
        nit_instituicoes=nit_instituicoes,
        pesquisadores=pesquisadores,
        pis=pis,
        rejeitados={
            "territorios": len(territorios_inv),
            "nit_instituicoes": len(nit_instituicoes_inv),
            "pesquisadores": len(pesquisadores_inv),
            "pis": len(pis_inv),
        },
    )

    empty = [
        name
        for name, records in (
            ("territorios", prepared.territorios),
            ("nit_instituicoes", prepared.nit_instituicoes),
            ("pesquisadores", prepared.pesquisadores),
            ("pis", prepared.pis),
        )
        if not records
    ]
    if empty:
        raise ETLError(
            "Nenhum registro válido após validação para: "
            + ", ".join(empty)
        )

    logger.info(
        "Registros preparados para carga canônica: territórios=%d, "
        "instituições/NITs=%d, pesquisadores=%d, PIs=%d (rejeitados=%s)",
        len(prepared.territorios),
        len(prepared.nit_instituicoes),
        len(prepared.pesquisadores),
        len(prepared.pis),
        prepared.rejeitados,
    )
    return prepared


def run(ref_period: str | None = None) -> dict[str, object]:
    """Executa a carga canônica completa a partir do staging."""
    if ref_period:
        logger.debug(
            "Período de referência '%s' informado, mas não se aplica à "
            "carga canônica (procedência vem dos lotes do staging).",
            ref_period,
        )

    with connect() as conn:
        payloads, lotes = fetch_completed_staging(conn)
        validate_required_sources(payloads)
        prepared = prepare_records(payloads)

        loader = CanonicalLoader(conn)
        contagens = loader.carregar_tudo(
            registros_territorios=prepared.territorios,
            registros_municipios=prepared.territorios,
            registros_instituicoes=prepared.nit_instituicoes,
            registros_nits=prepared.nit_instituicoes,
            registros_pesquisadores=prepared.pesquisadores,
            registros_pis=prepared.pis,
        )

    summary: dict[str, object] = {
        "source_system": "canonical",
        "staging": {
            "lotes_concluidos": lotes,
            "registros_por_fonte": {
                source: len(payloads.get(source, []))
                for source in REQUIRED_SOURCES
            },
        },
        "preparados": {
            "territorios": len(prepared.territorios),
            "instituicoes": len(prepared.nit_instituicoes),
            "nits": sum(
                1 for r in prepared.nit_instituicoes if r.get("tem_nit")
            ),
            "pesquisadores": len(prepared.pesquisadores),
            "pis": len(prepared.pis),
        },
        "rejeitados": prepared.rejeitados,
        "canonical": contagens,
    }
    logger.info("Pipeline 'canonical' concluído: %s", summary)
    return summary


__all__ = [
    "run",
    "REQUIRED_SOURCES",
    "PreparedRecords",
    "fetch_completed_staging",
    "validate_required_sources",
    "prepare_records",
]
