"""Transformação: Propriedade Intelectual (BADEPI) — Patentes.

Alinhado ao modelo simplificado do backend:
propriedade_intelectual mantém identificador_badepi, titulo, tipo_pi,
numero_processo, data_deposito, data_publicacao, situacao e
data_atualizacao_fonte.

Filtragem: apenas PIs cujo depositante corresponda a uma das instituições
com NIT mapeado. A candidatura NIT–PI é criada por vínculo institucional
(metodo_identificacao = VINCULO_INSTITUICAO).
"""

from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)

# Instituições do nosso escopo com NIT (sigla -> palavras-chave normalizadas).
INSTITUICAO_KEYWORDS: dict[str, list[str]] = {
    "UFBA": ["UNIVERSIDADE FEDERAL DA BAHIA", "UFBA"],
    "UNEB": ["UNIVERSIDADE DO ESTADO DA BAHIA", "UNEB"],
    "UESC": ["UNIVERSIDADE ESTADUAL DE SANTA CRUZ", "UESC"],
    "UESB": ["UNIVERSIDADE ESTADUAL DO SUDOESTE DA BAHIA", "UESB"],
    "UEFS": ["UNIVERSIDADE ESTADUAL DE FEIRA DE SANTANA", "UEFS"],
    "UFRB": ["UNIVERSIDADE FEDERAL DO RECONCAVO DA BAHIA", "UFRB"],
    "UFSB": ["UNIVERSIDADE FEDERAL DO SUL DA BAHIA", "UFSB"],
    "UFOB": ["UNIVERSIDADE FEDERAL DO OESTE DA BAHIA", "UFOB"],
    "EBMSP": ["ESCOLA BAHIANA DE MEDICINA", "BAHIANA"],
    "IF Baiano": ["INSTITUTO FEDERAL", "BAIANO"],
    "SENAI/CIMATEC": ["CIMATEC"],
    "Fiocruz": ["GONCALO MONIZ", "FIOCRUZ"],
}

TIPO_PI_POR_ASSET = {
    "patente": "Patente de invenção",
    "programa_computador": "Programa de computador",
    "desenho_industrial": "Desenho industrial",
    "marca": "Marca",
    "indicacao_geografica": "Indicação geográfica",
    "contrato": "Contrato de tecnologia",
    "topografia_circuito_integrado": "Topografia de circuito integrado",
}


def _norm(text) -> str:
    if text is None:
        return ""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).upper().strip()


def identificar_instituicao(nome_depositante: str) -> str | None:
    """Retorna a sigla da instituição correspondente, ou None."""
    n = _norm(nome_depositante)
    for sigla, keywords in INSTITUICAO_KEYWORDS.items():
        if all(k in n for k in keywords[:1]) and any(k in n for k in keywords):
            # exige ao menos a primeira keyword (mais específica) e outra
            pass
    # aplicação simples: primeira keyword distintiva presente
    for sigla, keywords in INSTITUICAO_KEYWORDS.items():
        if keywords and keywords[0] in n:
            return sigla
    return None


def _extrair_depositantes(record: dict) -> list[dict]:
    out = []
    for dep in record.get("depositantes", []) or []:
        nome = (dep.get("NM_COMPLET_PFPJ") or "").strip()
        tipo = (dep.get("CD_TIPO_PFPJ") or "").strip()
        if tipo != "J":
            continue
        sigla = identificar_instituicao(nome)
        if sigla is None:
            continue
        out.append(
            {
                "instituicao_sigla": sigla,
                "papel": "depositante",
                "nome_original": nome,
            }
        )
    # deduplicar por sigla
    seen: set[str] = set()
    uniq = []
    for d in out:
        if d["instituicao_sigla"] in seen:
            continue
        seen.add(d["instituicao_sigla"])
        uniq.append(d)
    return uniq


def _extrair_inventores(record: dict) -> list[str]:
    nomes = []
    seen: set[str] = set()
    for inv in record.get("inventores", []) or []:
        nome = (inv.get("NM_COMPLET_PFPJ") or "").strip()
        if not nome:
            continue
        if nome in seen:
            continue
        seen.add(nome)
        nomes.append(nome)
    return nomes


def transform(records: list[dict]) -> list[dict]:
    """Normaliza registros combinados em registros de PI (um por depósito)."""
    normalized = []
    for record in records:
        dep = record.get("deposito") or {}
        no_pedido = (dep.get("NO_PEDIDO") or "").strip()
        titulo = None
        for key, val in dep.items():
            if (key.startswith("NM_TITULO") or key in {"NM_IG", "NM_MARCA", "CODSERVICO"}) and val:
                titulo = str(val).strip()
                break
        asset = record.get("asset_type", "patente")
        tipo_pi = TIPO_PI_POR_ASSET.get(asset, asset)
        data_deposito = (dep.get("DT_DEPOSITO") or dep.get("DT_ENTRADA_INPI") or "").strip() or None
        data_publicacao = None

        instituicoes = _extrair_depositantes(record)
        inventores = _extrair_inventores(record)

        normalized.append(
            {
                "identificador_badepi": no_pedido,
                "titulo": titulo or None,
                "tipo_pi": tipo_pi,
                "numero_processo": no_pedido or None,
                "data_deposito": data_deposito,
                "data_publicacao": data_publicacao,
                "situacao": None,
                "data_atualizacao_fonte": None,
                "asset_type": asset,
                "instituicoes": instituicoes,
                "inventores": inventores,
                "tem_instituicao_alvo": bool(instituicoes),
            }
        )
    logger.info("Transformados %d registros de PI", len(normalized))
    return normalized


def validate(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa registros válidos (com instituição alvo) e inválidos."""
    valid: list[dict] = []
    invalid: list[dict] = []
    seen_ids: set[str] = set()

    for record in records:
        motivo = None
        if not record["identificador_badepi"]:
            motivo = "identificador ausente"
        elif not record["tipo_pi"]:
            motivo = "tipo_pi ausente"
        elif not record["tem_instituicao_alvo"]:
            motivo = "sem instituição com NIT"
        elif record["identificador_badepi"] in seen_ids:
            motivo = "identificador duplicado no lote"

        if motivo:
            invalid.append(record)
            logger.debug("Registro rejeitado (%s): %s", motivo, record["identificador_badepi"] or "<vazio>")
        else:
            seen_ids.add(record["identificador_badepi"])
            valid.append(record)

    logger.info("Validação PI: %d válidos, %d rejeitados", len(valid), len(invalid))
    return valid, invalid
