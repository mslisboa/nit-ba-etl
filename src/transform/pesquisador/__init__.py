"""Transformação: Pesquisadores (SIMCC)."""

from .normalizacao import (
    INSTITUICOES_ALVO,
    SIGLA_MAP,
    transform,
    validate,
)

__all__ = ["INSTITUICOES_ALVO", "SIGLA_MAP", "transform", "validate"]
