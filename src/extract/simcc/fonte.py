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
import random
import time
import urllib.error
import urllib.parse
import urllib.request

from common.exceptions import ConfigurationError, ExtractionError, FormatError

logger = logging.getLogger(__name__)

DEFAULT_SIMCC_BASE_URL = "https://observatoriocti.secti.ba.gov.br/simcc/api"
ENV_SIMCC_BASE_URL = "ETL_SIMCC_BASE_URL"
ENV_SIMCC_PAGE_SIZE = "ETL_SIMCC_PAGE_SIZE"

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

# Página menor reduz o volume por requisição e a incidência de 502 do
# gateway; sobrescrita por ETL_SIMCC_PAGE_SIZE quando necessário.
_PAGE_SIZE = 100
_MAX_PAGE_SIZE = 500
_INSTITUTION_PAGE_SIZE = 500
_PAGE_PAUSE_SECONDS = 0.3

# Resiliência a falhas transitórias do servidor do SIMCC: o nginx
# responde 502 intermitentemente em páginas grandes (ver docs/sources.md).
_RETRY_ATTEMPTS = 5
_RETRY_BASE_SECONDS = 2.0
_RETRY_MAX_JITTER_SECONDS = 0.5
_RETRYABLE_HTTP_STATUS = frozenset({502, 503, 504})


def get_base_url(env: dict[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    url = source.get(ENV_SIMCC_BASE_URL, "").strip()
    return (url or DEFAULT_SIMCC_BASE_URL).rstrip("/")


def get_page_size(env: dict[str, str] | None = None) -> int:
    """Retorna o tamanho de página da API de pesquisadores.

    Default: `_PAGE_SIZE` (100). Sobrescrito por ETL_SIMCC_PAGE_SIZE,
    validado entre 1 e 500 (limite aceito pela API).
    """
    source = env if env is not None else os.environ
    raw = source.get(ENV_SIMCC_PAGE_SIZE, "").strip()
    if not raw:
        return _PAGE_SIZE
    try:
        value = int(raw)
    except ValueError:
        raise ConfigurationError(
            f"{ENV_SIMCC_PAGE_SIZE} inválido: '{raw}'. Informe um inteiro."
        ) from None
    if not 1 <= value <= _MAX_PAGE_SIZE:
        raise ConfigurationError(
            f"{ENV_SIMCC_PAGE_SIZE} inválido: {value}. "
            f"Intervalo aceito: 1 a {_MAX_PAGE_SIZE}."
        )
    return value


def _retry_delay(attempt: int) -> float:
    """Espera exponencial (2s, 4s, 8s...) com jitter para evitar sincronismo."""
    base = _RETRY_BASE_SECONDS * (2 ** (attempt - 1))
    return base + random.uniform(0, _RETRY_MAX_JITTER_SECONDS)


def _fetch_json(url: str, *, timeout: float = 60.0) -> object:
    logger.debug("GET %s", url)
    error = ""
    for attempt in range(1, _RETRY_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                if response.status != 200:
                    raise ExtractionError(f"HTTP {response.status} em {url}")
                body = response.read()
        except ExtractionError:
            raise
        except urllib.error.HTTPError as exc:
            # Apenas falhas transitórias do gateway são repetidas; erros
            # de contrato (4xx) devem interromper imediatamente.
            if exc.code not in _RETRYABLE_HTTP_STATUS:
                raise ExtractionError(f"HTTP {exc.code} em {url}: {exc.reason}") from exc
            error = f"HTTP {exc.code} em {url}: {exc.reason}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = f"Falha de rede em {url}: {exc}"
        else:
            try:
                return json.loads(body)
            except (ValueError, UnicodeDecodeError) as exc:
                raise FormatError(f"Resposta não-JSON do SIMCC ({url}): {exc}") from exc

        if attempt == _RETRY_ATTEMPTS:
            raise ExtractionError(f"{error} (após {_RETRY_ATTEMPTS} tentativas)")

        delay = _retry_delay(attempt)
        logger.warning(
            "%s; tentativa %d/%d falhou, repetindo em %.1fs",
            error,
            attempt,
            _RETRY_ATTEMPTS,
            delay,
        )
        time.sleep(delay)

    # Inalcançável: o laço sempre retorna ou levanta exceção.
    raise ExtractionError(f"Falha ao obter {url}")


def fetch_institutions(base_url: str) -> list[dict]:
    """Lista as instituições do SIMCC (com contagem de pesquisadores)."""
    url = f"{base_url}/institution?page=1&lenght={_INSTITUTION_PAGE_SIZE}"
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


def fetch_researchers_page(
    base_url: str, institution_id: str, page: int, page_size: int | None = None
) -> list[dict]:
    size = page_size if page_size is not None else get_page_size()
    params = urllib.parse.urlencode(
        {"institution_id": institution_id, "page": page, "lenght": size}
    )
    url = f"{base_url}/researchers?{params}"
    data = _fetch_json(url)
    if not isinstance(data, list):
        raise FormatError(f"Resposta inesperada em {url}.")
    return data


def extract_pesquisadores(
    base_url: str | None = None,
    target_acronyms: set[str] | None = None,
    page_size: int | None = None,
) -> tuple[list[dict], list[tuple[str, str]]]:
    """Extrai pesquisadores das instituições alvo presentes no SIMCC.

    Retorna (pesquisadores, pares (institution_id, acronym) processados).
    Cada pesquisador é o objeto original da API.

    `page_size` sobrescreve o tamanho de página (default: `get_page_size()`,
    configurável por ETL_SIMCC_PAGE_SIZE).
    """
    url = base_url or get_base_url()
    target = target_acronyms or TARGET_ACRONYMS
    size = page_size if page_size is not None else get_page_size()

    institutions = fetch_institutions(url)
    pairs = _target_institution_ids(institutions, target)
    logger.info(
        "SIMCC: %d instituições alvo encontradas (página de %d)",
        len(pairs),
        size,
    )

    all_researchers: list[dict] = []
    for inst_id, acronym in pairs:
        page = 1
        while True:
            page_rows = fetch_researchers_page(url, inst_id, page, page_size=size)
            if not page_rows:
                break
            all_researchers.extend(page_rows)
            logger.info(
                "SIMCC %s: página %d obtida (%d pesquisadores acumulados)",
                acronym,
                page,
                len(all_researchers),
            )
            if len(page_rows) < size:
                break
            page += 1
            time.sleep(_PAGE_PAUSE_SECONDS)

    logger.info("SIMCC: extração concluída — %d pesquisadores", len(all_researchers))
    return all_researchers, pairs
