"""Transformação: Propriedade Intelectual (BADEPI)."""

from .normalizacao import (
    INSTITUICAO_KEYWORDS,
    TIPO_PI_POR_ASSET,
    identificar_instituicao,
    transform,
    validate,
)

__all__ = [
    "INSTITUICAO_KEYWORDS",
    "TIPO_PI_POR_ASSET",
    "identificar_instituicao",
    "transform",
    "validate",
]
