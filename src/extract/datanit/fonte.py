"""Extração: DATANIT (base nacional de NITs).

Fonte: planilha pública do Google Sheets publicada em
https://datanit.netlify.app/ (aba UF, colunas: Universidade, Sigla,
UF, Pública/Privada, Nit (Nome), Link, Endereço, Sobre, Instagram).

A planilha não informa período de referência; o lote registra a data
de obtenção. A URL é sobrescrita por ETL_DATANIT_CSV_URL quando
necessário (nenhum segredo envolvido).

A extração preserva o conteúdo original (architecture.md §5.1); a
normalização ocorre em src.transform.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import urllib.request

from common.exceptions import ExtractionError, FormatError

logger = logging.getLogger(__name__)

DEFAULT_DATANIT_CSV_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "12A8LfJYO9DL-B-tCU4iRAT_DIuFyhF_haF7PsI5jWeU/pub"
    "?gid=2048839010&single=true&output=csv"
)
ENV_DATANIT_URL = "ETL_DATANIT_CSV_URL"

UF_ALVO = "BA"


def get_csv_url(env: dict[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    url = source.get(ENV_DATANIT_URL, "").strip()
    return url or DEFAULT_DATANIT_CSV_URL


def _fetch_text(url: str, *, timeout: float = 30.0) -> str:
    logger.debug("GET %s", url)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                raise ExtractionError(f"HTTP {response.status} em {url}")
            raw = response.read()
    except ExtractionError:
        raise
    except urllib.error.HTTPError as exc:
        raise ExtractionError(f"HTTP {exc.code} em {url}: {exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ExtractionError(f"Falha de rede em {url}: {exc}") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FormatError(f"Resposta não-UTF-8 do DATANIT ({url}): {exc}") from exc


def extract_datanit(env: dict[str, str] | None = None) -> tuple[list[dict], str]:
    """Extrai as linhas do DATANIT cuja UF é a Bahia.

    Retorna (linhas, url). Cada linha é o dicionário original do CSV,
    preservado sem modificação.
    """
    url = get_csv_url(env)
    text = _fetch_text(url)
    try:
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise FormatError(f"CSV do DATANIT sem cabeçalho ({url}).")
        rows = [row for row in reader if (row.get("UF") or "").strip().upper() == UF_ALVO]
    except csv.Error as exc:
        raise FormatError(f"CSV do DATANIT inválido ({url}): {exc}") from exc

    logger.info("DATANIT: %d registros da Bahia extraídos de %s", len(rows), url)
    return rows, url
