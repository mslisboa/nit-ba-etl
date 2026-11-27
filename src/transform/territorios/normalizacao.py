"""Transformação dos dados territoriais extraídos da SEI (§5.2).

Nesta camada o registro original já está preservado em staging
(payload bruto); aqui produz-se a versão normalizada para validação
e para carga futura, sem alterar a origem.

Regras aplicadas (sources.md §8.4 e data-model.md):
- Trim de bordas em campos textuais;
- Código do município: sequência numérica de 7 dígitos iniciada por
  '29' (código IBGE do estado da Bahia) — identificador oficial;
- Código do TI: 2 dígitos (01..27);
- Cada município deve estar associado a exatamente um território:
  duplicidade de código de município gera rejeição, nunca carga
  silenciosa;
- Não realizar atribuições territoriais por semelhança de nomes.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# Campos normalizados (nomes alinhados ao modelo de dados conceitual).
FIELD_MUNICIPIO_COD = "codigomunicipio"
FIELD_MUNICIPIO_NOME = "nomemunicipio"
FIELD_TI_COD = "codigoterritorioidentidade"
FIELD_TI_NOME = "nometerrritorioidentidade"

TEXT_FIELDS = (
    FIELD_MUNICIPIO_COD,
    FIELD_MUNICIPIO_NOME,
    FIELD_TI_COD,
    FIELD_TI_NOME,
)

# Registros esperados do universo da fonte (valores verificados na
# inspeção da camada SOC_GERAL_MUNICIPIO_2018_ATU_2018_10_29):
EXPECTED_MUNICIPIOS = 417
EXPECTED_TERRITORIOS = 27

COD_MUNICIPIO_RE = re.compile(r"^29\d{5}$")
COD_TI_RE = re.compile(r"^\d{2}$")


def transform(records: list[dict]) -> list[dict]:
    """Normaliza os registros mantendo apenas os campos de referência.

    Valores ausentes tornam-se string vazia (o dado ausente nunca é
    convertido em número ou zero — AGENTS.md §3); a validação decide
    o que rejeitar.
    """
    normalized = []
    for record in records:
        normalized.append(
            {field: str(record.get(field) or "").strip() for field in TEXT_FIELDS}
        )
    logger.info("Transformados %d registros territoriais", len(normalized))
    return normalized


def validate(
    records: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Separa registros válidos e inválidos (§5.3).

    Critérios de rejeição por registro:
    - campo obrigatório vazio;
    - código de município fora do padrão IBGE/BA (7 dígitos, '29');
    - código de TI fora do padrão (2 dígitos);
    - município duplicado no conjunto.

    A contagem total de municípios/territórios divergente do universo
    esperado é registrada como aviso (a fonte pode evoluir), sem
    bloquear a carga bruta em staging.
    """
    valid: list[dict] = []
    invalid: list[dict] = []
    seen_municipios: set[str] = set()

    for record in records:
        motivo = None
        if any(not record[field] for field in TEXT_FIELDS):
            motivo = "campo obrigatório ausente"
        elif not COD_MUNICIPIO_RE.match(record[FIELD_MUNICIPIO_COD]):
            motivo = "código de município fora do padrão IBGE/BA"
        elif not COD_TI_RE.match(record[FIELD_TI_COD]):
            motivo = "código de território fora do padrão"
        elif record[FIELD_MUNICIPIO_COD] in seen_municipios:
            motivo = "município duplicado no lote"

        if motivo:
            invalid.append(record)
            logger.warning(
                "Registro rejeitado (%s): %s",
                motivo,
                record[FIELD_MUNICIPIO_COD] or "<vazio>",
            )
        else:
            seen_municipios.add(record[FIELD_MUNICIPIO_COD])
            valid.append(record)

    municipios = {r[FIELD_MUNICIPIO_COD] for r in valid}
    territorios = {r[FIELD_TI_COD] for r in valid}
    if len(municipios) != EXPECTED_MUNICIPIOS:
        logger.warning(
            "Universo de municípios divergente: %d (esperado %d)",
            len(municipios),
            EXPECTED_MUNICIPIOS,
        )
    if len(territorios) != EXPECTED_TERRITORIOS:
        logger.warning(
            "Universo de territórios divergente: %d (esperado %d)",
            len(territorios),
            EXPECTED_TERRITORIOS,
        )

    logger.info(
        "Validação territorial: %d válidos, %d rejeitados",
        len(valid),
        len(invalid),
    )
    return valid, invalid
