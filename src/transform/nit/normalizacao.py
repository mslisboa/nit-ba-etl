"""Transformação: NITs e Instituições (DATANIT + curadoria manual).

Alinhado ao modelo simplificado do backend (docs/data-model.md):
instituicao mantém nome, sigla, tipo, natureza, site; nit mantém
nome, sigla, site, email, situacao (id_instituicao é resolvido na
carga canônica). Campos não canônicos da fonte (Endereço, Sobre,
Instagram) são preservados no payload bruto do staging e mantidos
aqui apenas como informação auxiliar.
"""

from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)

# Universo esperado (10 NITs na DATANIT + 2 manuais = 12; 12 instituições
# na DATANIT + 2 manuais = 14, das quais 2 sem NIT).
EXPECTED_NITS = 12
EXPECTED_INSTITUICOES = 14
NATUREZAS_VALIDAS = {"Pública", "Privada"}

# Campos canônicos normalizados.
CAMPOS = (
    "instituicao_nome",
    "instituicao_sigla",
    "instituicao_tipo",
    "instituicao_natureza",
    "instituicao_site",
    "nit_nome",
    "nit_sigla",
    "nit_site",
    "nit_email",
    "nit_situacao",
    "uf",
    "endereco",
    "sobre",
    "instagram",
    "tem_nit",
    "fonte",
)


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def _mapear_cabecalho(raw: dict) -> dict[str, str]:
    """Mapeia uma linha bruta (cabeçalhos variados) para campos canônicos."""
    out: dict[str, str] = {c: "" for c in CAMPOS if c not in {"tem_nit", "fonte"}}
    out["tem_nit"] = False  # type: ignore[assignment]
    out["fonte"] = ""
    for key, value in raw.items():
        slug = _slug(key or "")
        val = (value or "").strip() if isinstance(value, str) else (value if value is not None else "")
        val = val.strip() if isinstance(val, str) else val
        if slug in {"universidade", "instituicao", "nome_instituicao"}:
            out["instituicao_nome"] = val
        elif slug in {"sigla_universidade", "sigla_uinversidade", "sigla", "sigla_instituicao"}:
            out["instituicao_sigla"] = val
        elif slug == "uf":
            out["uf"] = val.upper()
        elif slug in {"publica_ou_privada", "natureza", "tipo_administrativo"}:
            out["instituicao_natureza"] = val
        elif slug in {"nit_nome", "nit", "nome_nit", "nucleo"}:
            out["nit_nome"] = val
            out["tem_nit"] = bool(val and val.strip() not in {"-", "–", "—"})
        elif slug in {"link", "site", "url"}:
            out["instituicao_site"] = val
            if out["tem_nit"]:
                out["nit_site"] = val
        elif slug in {"endereco", "address"}:
            out["endereco"] = val
        elif slug in {"sobre", "descricao", "description"}:
            out["sobre"] = val
        elif slug in {"instagram", "ig"}:
            out["instagram"] = val
    if not out["tem_nit"]:
        out["nit_nome"] = ""
    # tipo institucional não é fornecido pela fonte; permanece vazio.
    return out


def transform(records: list[dict]) -> list[dict]:
    """Normaliza os registros preservando a distinção NIT/instituição."""
    normalized = [_mapear_cabecalho(r) for r in records]
    logger.info("Transformados %d registros de NIT/instituição", len(normalized))
    return normalized


def validate(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa registros válidos e inválidos (§5.3).

    Critérios de rejeição por registro:
    - instituição ou sigla ausentes;
    - UF diferente de BA;
    - natureza fora de {Pública, Privada} quando informada;
    - NIT informado sem nome;
    - sigla de instituição duplicada no lote.
    """
    valid: list[dict] = []
    invalid: list[dict] = []
    seen_siglas: set[str] = set()

    for record in records:
        motivo = None
        if not record["instituicao_nome"]:
            motivo = "nome da instituição ausente"
        elif not record["instituicao_sigla"]:
            motivo = "sigla da instituição ausente"
        elif record["uf"] != "BA":
            motivo = "UF diferente de BA"
        elif record["instituicao_natureza"] and record["instituicao_natureza"] not in NATUREZAS_VALIDAS:
            motivo = "natureza inválida"
        elif record["tem_nit"] and not record["nit_nome"]:
            motivo = "NIT informado sem nome"
        elif record["instituicao_sigla"] in seen_siglas:
            motivo = "instituição duplicada no lote"

        if motivo:
            invalid.append(record)
            logger.warning(
                "Registro rejeitado (%s): %s",
                motivo,
                record["instituicao_sigla"] or "<vazio>",
            )
        else:
            seen_siglas.add(record["instituicao_sigla"])
            valid.append(record)

    nits = sum(1 for r in valid if r["tem_nit"])
    if nits != EXPECTED_NITS:
        logger.warning("Universo de NITs divergente: %d (esperado %d)", nits, EXPECTED_NITS)
    if len(valid) != EXPECTED_INSTITUICOES:
        logger.warning(
            "Universo de instituições divergente: %d (esperado %d)",
            len(valid),
            EXPECTED_INSTITUICOES,
        )

    logger.info("Validação NIT/instituição: %d válidos, %d rejeitados", len(valid), len(invalid))
    return valid, invalid
