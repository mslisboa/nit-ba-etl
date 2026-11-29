"""Fonte SIMCC (Observatório CT&I da Bahia): pesquisadores."""

from .fonte import (
    DEFAULT_SIMCC_BASE_URL,
    ENV_SIMCC_BASE_URL,
    TARGET_ACRONYMS,
    extract_pesquisadores,
    fetch_institutions,
    get_base_url,
)

__all__ = [
    "DEFAULT_SIMCC_BASE_URL",
    "ENV_SIMCC_BASE_URL",
    "TARGET_ACRONYMS",
    "extract_pesquisadores",
    "fetch_institutions",
    "get_base_url",
]
