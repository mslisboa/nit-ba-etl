"""Extração: BADEPI (INPI) — Propriedade Intelectual.

Fonte: arquivos CSV baixados manualmente do site do INPI
(https://www.gov.br/inpi/pt-br/inpi-data/dados-e-series-temporais/badepi),
sem API. Os arquivos ficam em data/raw/badepi/ (não versionados, por
tamanho) e são lidos localmente.

Suporta múltiplos tipos de ativo (patentes, programas de computador,
desenhos industriais, marcas, indicações geográficas, contratos,
topografias), desde que os arquivos sigam o padrão
badepiv12_<prefixo>_<tabela>.csv.

A extração preserva o conteúdo original (architecture.md §5.1): cada
registro é um dicionário combinado com as linhas de depósito,
depositantes e inventores/autores correspondentes.
"""

from __future__ import annotations

import csv
import logging
import re
from collections import defaultdict
from pathlib import Path

from common.config import get_data_dir
from common.exceptions import FormatError

logger = logging.getLogger(__name__)

# Mapeamento prefixo do arquivo -> tipo de ativo.
PREFIX_TO_ASSET = {
    "ptn": "patente",
    "prg": "programa_computador",
    "di": "desenho_industrial",
    "mrc": "marca",
    "ig": "indicacao_geografica",
    "ctt": "contrato",
    "tci": "topografia_circuito_integrado",
}

ENV_BADEPI_DIR = "ETL_BADEPI_DIR"

DEPOSITO_SUFFIX = "deposito.csv"
DEPOSITANTE_SUFFIX = "depositante.csv"
INVENTOR_SUFFIXES = ("inventor.csv", "autor.csv")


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


def _find_inventor_file(directory: Path, prefix: str) -> Path | None:
    for suffix in INVENTOR_SUFFIXES:
        candidate = directory / f"badepiv12_{prefix}_{suffix.replace('.csv','')}.csv".replace("_csv", ".csv")
        # build properly
        pass
    for suffix in INVENTOR_SUFFIXES:
        candidate = directory / f"badepiv12_{prefix}_{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _asset_type(prefix: str) -> str:
    return PREFIX_TO_ASSET.get(prefix, prefix)


def extract_badepi_assets(data_dir: Path | None = None) -> tuple[list[dict], Path, list[str]]:
    """Extrai registros combinados de todos os ativos disponíveis.

    Retorna (registros, diretório, asset_types_processados). Cada registro
    contém asset_type, deposito, depositantes e inventores/autores.
    """
    directory = _resolve_dir(data_dir)
    if not directory.is_dir():
        raise FormatError(f"Diretório BADEPI ausente: {directory}.")

    # Descobre arquivos de depósito disponíveis.
    deposito_files = sorted(directory.glob("badepiv12_*_deposito.csv"))
    if not deposito_files:
        raise FormatError(f"Nenhum arquivo de depósito BADEPI encontrado em {directory}.")

    from transform.propriedade_intelectual.normalizacao import identificar_instituicao

    all_records: list[dict] = []
    asset_types: list[str] = []

    for dep_path in deposito_files:
        m = re.match(r"badepiv12_([a-z]+)_deposito\.csv", dep_path.name)
        if not m:
            continue
        prefix = m.group(1)
        asset_type = _asset_type(prefix)
        asset_types.append(asset_type)

        depositante_path = directory / f"badepiv12_{prefix}_depositante.csv"
        inventor_path = _find_inventor_file(directory, prefix)

        deposito_rows = _read_csv(dep_path)
        depositante_rows = _read_csv(depositante_path) if depositante_path.is_file() else []
        inventor_rows = _read_csv(inventor_path) if inventor_path is not None else []

        # NO_PEDIDO com ao menos um depositante de instituição alvo.
        target_pedidos: set[str] = set()
        for dep in depositante_rows:
            if (dep.get("CD_TIPO_PFPJ") or "").strip() not in ("", "J"):
                # aceita vazio ou J (pessoa jurídica)
                pass
            if (dep.get("CD_TIPO_PFPJ") or "").strip() not in ("", "J"):
                continue
            nome = (dep.get("NM_COMPLET_PFPJ") or "").strip()
            if identificar_instituicao(nome) is None:
                continue
            no = (dep.get("NO_PEDIDO") or "").strip()
            if no:
                target_pedidos.add(no)

        depositantes_by = _group_by(
            [d for d in depositante_rows if (d.get("NO_PEDIDO") or "").strip() in target_pedidos],
            "NO_PEDIDO",
        )
        inventores_by = _group_by(
            [i for i in inventor_rows if (i.get("NO_PEDIDO") or "").strip() in target_pedidos],
            "NO_PEDIDO",
        )

        for dep in deposito_rows:
            no_pedido = (dep.get("NO_PEDIDO") or "").strip()
            if no_pedido not in target_pedidos:
                continue
            all_records.append(
                {
                    "asset_type": asset_type,
                    "deposito": dep,
                    "depositantes": depositantes_by.get(no_pedido, []),
                    "inventores": inventores_by.get(no_pedido, []),
                }
            )

        logger.info("BADEPI %s: processado", asset_type)

    logger.info("BADEPI: %d registros combinados de %d tipos de ativo", len(all_records), len(asset_types))
    return all_records, directory, asset_types


# Compatibilidade retroativa.
def extract_badepi_patentes(data_dir: Path | None = None) -> tuple[list[dict], Path]:
    records, directory, _ = extract_badepi_assets(data_dir)
    records = [r for r in records if r["asset_type"] == "patente"]
    return records, directory
