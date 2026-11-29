"""Extração: SIMCC (Observatório CT&I da Bahia).

Fonte: API REST documentada em
https://observatoriocti.secti.ba.gov.br/simcc/api/redoc

Estratégia para o MVP: extrair pesquisadores das instituições presentes
no SIMCC que correspondem às instituições com NIT mapeado (UFBA, UNEB,
UESC, UESB, UEFS, UFRB, UFSB, UFOB, EBMSP, SENAI CIMATEC). IF Baiano
e Fiocruz Bahia não estão no SIMCC e são ignorados nesta fase.

A extração é feita por instituição (filtro institution_id), com
paginação (lenght até 500). O payload original do pesquisador é
preservado (architecture.md §5.1).
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.parse
import urllib.request

from common.exceptions import ExtractionError, FormatError

logger = logging.getLogger(__name__)

DEFAULT_SIMCC_BASE_URL = "https://observatoriocti.secti.ba.gov.br/simcc/api"
ENV_SIMCC_BASE_URL = "ETL_SIMCC_BASE_URL"

# Siglas (no SIMCC) das instituições do nosso escopo que existem na fonte.
TARGET_ACRONYMS = {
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

_PAGE_SIZE = 500
_PAGE_PAUSE_SECONDS = 0.3


def get_base_url(env: dict[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    url = source.get(ENV_SIMCC_BASE_URL, "").strip()
    return (url or DEFAULT_SIMCC_BASE_URL).rstrip("/")


def _fetch_json(url: str, *, timeout: float = 60.0) -> object:
    logger.debug("GET %s", url)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                raise ExtractionError(f"HTTP {response.status} em {url}")
            body = response.read()
    except ExtractionError:
        raise
    except urllib.error.HTTPError as exc:
        raise ExtractionError(f"HTTP {exc.code} em {url}: {exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ExtractionError(f"Falha de rede em {url}: {exc}") from exc
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise FormatError(f"Resposta não-JSON do SIMCC ({url}): {exc}") from exc


def fetch_institutions(base_url: str) -> list[dict]:
    """Lista as instituições do SIMCC (com contagem de pesquisadores)."""
    url = f"{base_url}/institution?page=1&lenght=500"
    data = _fetch_json(url)
    if not isinstance(data, list):
        raise FormatError(f"Resposta inesperada em {url}.")
    return data


def _target_institution_ids(institutions: list[dict], target: set[str]) -> list[tuple[str, str]]:
    """Retorna [(id, acronym)] das instituições alvo presentes no SIMCC."""
    out = []
    for inst in institutions:
        acronym = (inst.get("acronym") or "").strip().upper()
        if acronym in {a.upper() for a in target} and inst.get("id"):
            out.append((str(inst["id"]), acronym))
    return out


def fetch_researchers_page(base_url: str, institution_id: str, page: int) -> list[dict]:
    params = urllib.parse.urlencode(
        {"institution_id": institution_id, "page": page, "lenght": _PAGE_SIZE}
    )
    url = f"{base_url}/researchers?{params}"
    data = _fetch_json(url)
    if not isinstance(data, list):
        raise FormatError(f"Resposta inesperada em {url}.")
    return data


def extract_pesquisadores(
    base_url: str | None = None,
    target_acronyms: set[str] | None = None,
) -> tuple[list[dict], list[tuple[str, str]]]:
    """Extrai pesquisadores das instituições alvo presentes no SIMCC.

    Retorna (pesquisadores, pares (institution_id, acronym) processados).
    Cada pesquisador é o objeto original da API.
    """
    url = base_url or get_base_url()
    target = target_acronyms or TARGET_ACRONYMS

    institutions = fetch_institutions(url)
    pairs = _target_institution_ids(institutions, target)
    logger.info("SIMCC: %d instituições alvo encontradas", len(pairs))

    all_researchers: list[dict] = []
    for inst_id, acronym in pairs:
        page = 1
        while True:
            page_rows = fetch_researchers_page(url, inst_id, page)
            if not page_rows:
                break
            all_researchers.extend(page_rows)
            logger.info(
                "SIMCC %s: página %d obtida (%d pesquisadores acumulados)",
                acronym,
                page,
                len(all_researchers),
            )
            if len(page_rows) < _PAGE_SIZE:
                break
            page += 1
            time.sleep(_PAGE_PAUSE_SECONDS)

    logger.info("SIMCC: extração concluída — %d pesquisadores", len(all_researchers))
    return all_researchers, pairs
