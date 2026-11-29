"""Fonte BADEPI (INPI): Propriedade Intelectual."""

from .fonte import (
    ASSET_TYPE,
    DEPOSITANTE_FILENAME,
    DEPOSITO_FILENAME,
    ENV_BADEPI_DIR,
    INVENTOR_FILENAME,
    extract_badepi_patentes,
)

__all__ = [
    "ASSET_TYPE",
    "DEPOSITANTE_FILENAME",
    "DEPOSITO_FILENAME",
    "ENV_BADEPI_DIR",
    "INVENTOR_FILENAME",
    "extract_badepi_patentes",
]
