"""Fonte de dados territoriais: SEI/Geoportal da Bahia (sources.md §8).

Fonte utilizada nesta fase (substitui o Observatório/SIMCC como fonte
primária, decisão registrada em docs/sources.md):

- Serviço REST oficial da SEI — SOC_GERAL_MUNICIPIO — que fornece, por
  município, o código IBGE e o Território de Identidade correspondente
  (código e nome), dispensando processamento geoespacial;
- Base de referência: SOC_GERAL_MUNICIPIO_2018_ATU_2018_10_29, com
  período de referência explícito (2018-10-29).

A lista de municípios extraída é a totalidade da Bahia (417): tabelas
de referência não dependem da existência de instituições.
"""

from .sei import (
    DEFAULT_TI_MUN_LAYER_URL,
    ENV_SEI_LAYER_URL,
    extract_municipios_tis,
)

__all__ = [
    "DEFAULT_TI_MUN_LAYER_URL",
    "ENV_SEI_LAYER_URL",
    "extract_municipios_tis",
]
