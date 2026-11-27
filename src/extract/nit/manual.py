"""Extração manual (curadoria) de NITs ausentes na DATANIT.

A curadoria é um arquivo CSV versionado em data/raw/nit/manual_nits.csv,
com os mesmos campos da DATANIT, preenchendo os NITs não presentes na
fonte automatizada (IF Baiano e Fiocruz Bahia).
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path

from common.config import get_data_dir
from common.exceptions import FormatError

logger = logging.getLogger(__name__)

MANUAL_RELATIVE_PATH = Path("raw") / "nit" / "manual_nits.csv"


def _resolve_path(data_dir: Path | None = None) -> Path:
    base = data_dir if data_dir is not None else get_data_dir()
    return base / MANUAL_RELATIVE_PATH


def extract_manual(data_dir: Path | None = None) -> tuple[list[dict], Path]:
    """Lê o CSV curado e retorna (linhas, caminho).

    Falha com FormatError se o arquivo estiver ausente ou ilegível.
    """
    path = _resolve_path(data_dir)
    if not path.is_file():
        raise FormatError(
            f"Arquivo de curadoria ausente: {path}. "
            "Inclua data/raw/nit/manual_nits.csv com os NITs ausentes na DATANIT."
        )
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise FormatError(f"CSV de curadoria sem cabeçalho: {path}.")
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise FormatError(f"Falha de leitura em {path}: {exc}") from exc

    logger.info("Curadoria manual: %d registros extraídos de %s", len(rows), path)
    return rows, path
