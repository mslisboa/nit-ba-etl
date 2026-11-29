"""Extração: BADEPI (INPI) — Propriedade Intelectual.

Fonte: arquivos CSV baixados manualmente do site do INPI
(https://www.gov.br/inpi/pt-br/inpi-data/dados-e-series-temporais/badepi),
sem API. Os arquivos ficam em data/raw/badepi/ (não versionados, por
tamanho) e são lidos localmente.

Esta primeira versão trata **Patentes** (prefixo 'ptn'). A generalização
para outros ativos (marcas, desenhos, programas de computador, etc.)
será feita após validação desta etapa.

Arquivos esperados para Patentes:
- badepiv12_ptn_deposito.csv   (NO_PEDIDO, ANO, DT_ENTRADA_INPI,
  DT_DEPOSITO, NM_TITULO_PATENTE)
- badepiv12_ptn_depositante.csv (NO_PEDIDO, NO_ORDEM, CD_TIPO_PFPJ,
  NO_CNPJ_CPF, NM_COMPLET_PFPJ, CD_PAIS_PFPJ, CD_UF_PFPJ, ...)
- badepiv12_ptn_inventor.csv    (NO_PEDIDO, NO_ORDEM, CD_ANONIMA,
  NO_CNPJ_CPF, NM_COMPLET_PFPJ, CD_PAIS_PFPJ, CD_UF_PFPJ, ...)

A extração preserva o conteúdo original (architecture.md §5.1): cada
registro é um dicionário combinado com as linhas de depósito,
depositantes e inventores correspondentes.
"""

from __future__ import annotations

import csv
import logging
from collections import defaultdict
from pathlib import Path

from common.config import get_data_dir
from common.exceptions import FormatError

logger = logging.getLogger(__name__)

ASSET_TYPE = "patente"
FILE_PREFIX = "ptn"

DEPOSITO_FILENAME = f"badepiv12_{FILE_PREFIX}_deposito.csv"
DEPOSITANTE_FILENAME = f"badepiv12_{FILE_PREFIX}_depositante.csv"
INVENTOR_FILENAME = f"badepiv12_{FILE_PREFIX}_inventor.csv"

ENV_BADEPI_DIR = "ETL_BADEPI_DIR"


def _resolve_dir(data_dir: Path | None = None) -> Path:
    base = data_dir if data_dir is not None else get_data_dir()
    return base / "raw" / "badepi"


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        raise FormatError(f"Arquivo BADEPI ausente: {path}.")
    try:
        with path.open(newline="", encoding="latin-1") as fh:
            reader = csv.DictReader(fh, delimiter=";")
            if reader.fieldnames is None:
                raise FormatError(f"CSV BADEPI sem cabeçalho: {path}.")
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise FormatError(f"Falha de leitura em {path}: {exc}") from exc
    logger.info("BADEPI %s: %d linhas lidas de %s", path.name, len(rows), path)
    return rows


def _group_by(rows: list[dict], key: str) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row.get(key) or "").strip()].append(row)
    return grouped


def extract_badepi_patentes(data_dir: Path | None = None) -> tuple[list[dict], Path]:
    """Extrai registros combinados de patentes (depósito + depositantes + inventores).

    Retorna (registros, diretório). Cada registro é um dicionário com:
      - asset_type: 'patente'
      - deposito: linha do deposito.csv
      - depositantes: lista de linhas do depositante.csv
      - inventores: lista de linhas do inventor.csv
    """
    directory = _resolve_dir(data_dir)
    deposito_path = directory / DEPOSITO_FILENAME
    depositante_path = directory / DEPOSITANTE_FILENAME
    inventor_path = directory / INVENTOR_FILENAME

    deposito_rows = _read_csv(deposito_path)
    depositante_rows = _read_csv(depositante_path)
    inventor_rows = _read_csv(inventor_path)

    # Filtragem prévia por instituição: apenas processos (NO_PEDIDO) cujo
    # depositante corresponda a uma das instituições do nosso escopo.
    # Evita carregar centenas de milhares de registros irrelevantes em staging.
    from transform.propriedade_intelectual.normalizacao import identificar_instituicao

    target_pedidos: set[str] = set()
    for dep in depositante_rows:
        if (dep.get("CD_TIPO_PFPJ") or "").strip() != "J":
            continue
        nome = (dep.get("NM_COMPLET_PFPJ") or "").strip()
        if identificar_instituicao(nome) is None:
            continue
        no = (dep.get("NO_PEDIDO") or "").strip()
        if no:
            target_pedidos.add(no)

    deposito_filtrado = [d for d in deposito_rows if (d.get("NO_PEDIDO") or "").strip() in target_pedidos]
    depositantes_by = _group_by(
        [d for d in depositante_rows if (d.get("NO_PEDIDO") or "").strip() in target_pedidos],
        "NO_PEDIDO",
    )
    inventores_by = _group_by(
        [i for i in inventor_rows if (i.get("NO_PEDIDO") or "").strip() in target_pedidos],
        "NO_PEDIDO",
    )

    records: list[dict] = []
    for dep in deposito_filtrado:
        no_pedido = (dep.get("NO_PEDIDO") or "").strip()
        records.append(
            {
                "asset_type": ASSET_TYPE,
                "deposito": dep,
                "depositantes": depositantes_by.get(no_pedido, []),
                "inventores": inventores_by.get(no_pedido, []),
            }
        )

    logger.info("BADEPI patentes: %d registros combinados (de %d depósitos)", len(records), len(deposito_rows))
    return records, directory
