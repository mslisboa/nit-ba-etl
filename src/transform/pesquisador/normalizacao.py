"""Transformação: Pesquisadores (SIMCC).

Alinhado ao modelo simplificado do backend: pesquisador mantém nome,
id_simcc, id_lattes e orcid. area_atuacao não é mais canônico.

O vínculo institucional é preservado como informação auxiliar
(instituicao_sigla, instituicao_nome, cidade, territorio) para a
futura carga em pesquisador_instituicao, mas não é parte da entidade
pesquisador.
"""

from __future__ import annotations

import logging
import unicodedata

logger = logging.getLogger(__name__)

# Siglas (no SIMCC) das instituições do nosso escopo.
INSTITUICOES_ALVO = {
    "UFBA",
    "UNEB",
    "UESC",
    "UESB",
    "UEFS",
    "UFRB",
    "UFSB",
    "UFOB",
    "EBMSP",
    "SENAI CIMATEC",
}

# Mapeamento de sigla SIMCC -> sigla canônica da instituição (Fase 2).
SIGLA_MAP = {
    "SENAI CIMATEC": "SENAI/CIMATEC",
}

CAMPOS = (
    "pesquisador_nome",
    "id_simcc",
    "id_lattes",
    "orcid",
    "instituicao_sigla",
    "instituicao_nome",
    "cidade",
    "territorio",
    "area_atuacao",
)


def _norm(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _mapear(raw: dict) -> dict:
    inst = raw.get("institution") or {}
    acronym = _norm(inst.get("acronym")).upper()
    sigla = SIGLA_MAP.get(acronym, acronym) if acronym else ""
    return {
        "pesquisador_nome": _norm(raw.get("name")),
        "id_simcc": _norm(raw.get("id")),
        "id_lattes": _norm(raw.get("lattes_id")),
        "orcid": _norm(raw.get("orcid")),
        "instituicao_sigla": sigla,
        "instituicao_nome": _norm(inst.get("name")),
        "cidade": _norm(inst.get("city") or raw.get("city")),
        "territorio": _norm(inst.get("identity_territory")),
        "area_atuacao": _norm(raw.get("area")),
    }


def transform(records: list[dict]) -> list[dict]:
    normalized = [_mapear(r) for r in records]
    logger.info("Transformados %d pesquisadores", len(normalized))
    return normalized


def validate(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa registros válidos e inválidos.

    Critérios de rejeição:
    - nome ausente;
    - id_simcc ausente;
    - instituição presente mas fora do escopo (sigla não alvo).
    Pesquisadores sem instituição vinculada são mantidos (vínculo opcional).
    """
    valid: list[dict] = []
    invalid: list[dict] = []
    seen: set[str] = set()

    for record in records:
        motivo = None
        if not record["pesquisador_nome"]:
            motivo = "nome ausente"
        elif not record["id_simcc"]:
            motivo = "id_simcc ausente"
        elif record["instituicao_sigla"] and record["instituicao_sigla"] not in INSTITUICOES_ALVO and record["instituicao_sigla"] not in SIGLA_MAP.values():
            motivo = "instituição fora do escopo"
        elif record["id_simcc"] in seen:
            motivo = "pesquisador duplicado no lote"

        if motivo:
            invalid.append(record)
            logger.warning("Registro rejeitado (%s): %s", motivo, record["id_simcc"] or "<vazio>")
        else:
            seen.add(record["id_simcc"])
            valid.append(record)

    logger.info("Validação pesquisador: %d válidos, %d rejeitados", len(valid), len(invalid))
    return valid, invalid
