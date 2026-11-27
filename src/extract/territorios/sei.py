"""Extração: SEI/Geoportal da Bahia — municípios e Territórios de Identidade.

Fonte (decisão registrada em docs/sources.md §8):
    https://map.geo.sei.ba.gov.br/arcgis/rest/services/dados_sei/
    SOC_GERAL_MUNICIPIO/FeatureServer/0

Camada oficial mantida pela Superintendência de Estudos Econômicos e
Sociais da Bahia (SEI), que relaciona cada município da Bahia ao seu
Território de Identidade:

- codigomunicipio            — código IBGE do município (identificador oficial);
- nomemunicipio              — nome do município;
- codigoterritorioidentidade — código do TI;
- nometerrritorioidentidade  — nome do TI.

O payload preservado em staging é a resposta original do serviço,
sem modificação (architecture.md §5.1). A consulta não retorna
geometria (returnGeometry=false), pois o objetivo é a correspondência
município-território, não a malha espacial.

Período de referência: base SOC_GERAL_MUNICIPIO_2018_ATU_2018_10_29,
ou seja, 2018-10-29. O ano da divisão normativa é 2015 (Lei nº
13.468/2015); a versão com 27 TIs é confirmada pela camada
REG_TI_A_100K_2022_GCS_SIR_SEPLAN.

Requisições usam a biblioteca padrão (urllib), sem dependência
adicional (AGENTS.md §5).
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

# Camada SOC_GERAL_MUNICIPIO (dados_sei) — mapeamento município -> TI.
# Endpoint sobrescrito por ETL_SEI_TI_MUN_URL quando necessário (§config):
# nenhum segredo está envolvido, a variável existe apenas para flexibilidade.
DEFAULT_TI_MUN_LAYER_URL = (
    "https://map.geo.sei.ba.gov.br/arcgis/rest/services/dados_sei/"
    "SOC_GERAL_MUNICIPIO/FeatureServer/0"
)
ENV_SEI_LAYER_URL = "ETL_SEI_TI_MUN_URL"

# Campos utilizados do serviço. O payload preservado continua sendo a
# resposta completa do serviço; esta lista define apenas os campos
# obrigatórios para validação.
REQUIRED_FIELDS = (
    "codigomunicipio",
    "nomemunicipio",
    "codigoterritorioidentidade",
    "nometerrritorioidentidade",
)

# Paginação: o serviço devolve todos os registros em uma única chamada
# para esta camada, mas o limite é configurável no servidor. As
# requisições continuam com resultOffset até esgotar o conjunto.
_PAGE_SIZE = 1000
_PAGE_PAUSE_SECONDS = 0.5


def get_layer_url(env: dict[str, str] | None = None) -> str:
    """URL da camada a consultar, com override opcional por ambiente."""
    source = env if env is not None else os.environ
    url = source.get(ENV_SEI_LAYER_URL, "").strip()
    return url or DEFAULT_TI_MUN_LAYER_URL


def _build_query_url(
    layer_url: str,
    *,
    offset: int = 0,
    limit: int = _PAGE_SIZE,
) -> str:
    """Monta a URL de consulta REST (ArcGIS query) com os campos desejados."""
    params = urllib.parse.urlencode(
        {
            "where": "1=1",
            "outFields": ",".join(REQUIRED_FIELDS),
            "returnGeometry": "false",
            "resultOffset": offset,
            "resultRecordCount": limit,
            "f": "json",
        }
    )
    return f"{layer_url}/query?{params}"


def _fetch_json(url: str, *, timeout: float = 30.0) -> dict:
    """Executa a requisição HTTP e interpreta a resposta JSON.

    Erros de rede/HTTP viram ExtractionError; resposta JSON que não
    representa um objeto de serviço ArcGIS válido virá FormatError.
    """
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
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise FormatError(f"Resposta não-JSON do serviço SEI ({url}): {exc}") from exc
    if not isinstance(payload, dict):
        raise FormatError(f"Resposta inesperada do serviço SEI ({url}).")
    if payload.get("error"):
        raise ExtractionError(f"Erro do serviço SEI: {payload['error']}")
    return payload


def _page_features(url: str) -> tuple[list[dict], int]:
    """Baixa uma página de atributos e retorna (features, total_excedido)."""
    payload = _fetch_json(url)
    features = payload.get("features")
    if not isinstance(features, list):
        raise FormatError(f"Resposta sem 'features' do serviço SEI ({url}).")
    for feature in features:
        if not isinstance(feature.get("attributes"), dict):
            raise FormatError(f"Feature sem 'attributes' no serviço SEI ({url}).")
    exceeded = payload.get("exceededTransferLimit", False)
    return features, bool(exceeded)


def extract_municipios_tis(
    layer_url: str | None = None,
) -> tuple[list[dict], str]:
    """Extrai o mapeamento completo município -> Território de Identidade.

    Retorna (features, layer_url) — cada feature é o atributo original
    do serviço (dict), preservado sem modificação para o staging.

    A paginação é transparente: enquanto o serviço indicar
    exceededTransferLimit, a próxima página é requisitada.
    """
    url = layer_url or get_layer_url()
    all_features: list[dict] = []
    offset = 0
    while True:
        page_url = _build_query_url(url, offset=offset)
        features, exceeded = _page_features(page_url)
        all_features.extend(feature["attributes"] for feature in features)
        logger.info(
            "SEI: página obtida em offset=%d (%d features acumuladas)",
            offset,
            len(all_features),
        )
        if not exceeded or not features:
            break
        offset += len(features)
        time.sleep(_PAGE_PAUSE_SECONDS)

    logger.info(
        "SEI: extração concluída — %d registros de %s", len(all_features), url
    )
    return all_features, url
