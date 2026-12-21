"""Carga canônica: ETL → tabelas canônicas do backend.

Implementa o mapeamento definido em docs/mapping.md, respeitando o
schema físico versionado pelo backend (migração Alembic
e556ea815406). O ETL não cria, remove nem modifica tabelas
canônicas — apenas carrega dados nelas.

Princípios:
- Upsert idempotente por identificador externo (reexecuções não
  duplicam registros).
- Resolução de chaves internas (BIGINT) via SELECT → INSERT se
  ausente, respeitando a ordem de carga imposta pelas FKs.
- Transação com rollback em qualquer falha (architecture.md §5.4, §10).
- Nenhuma credencial no código: DSN lido de ETL_DATABASE_DSN.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from psycopg import Connection

from common.database import transaction
from common.exceptions import DatabaseError

logger = logging.getLogger(__name__)

# Valores fixos usados quando a fonte não fornece o campo.
DEFAULT_TIPO_LOCALIZACAO = "SEDE"
DEFAULT_STATUS_VALIDACAO = "PENDENTE"
DEFAULT_METODO_IDENTIFICACAO = "VINCULO_INSTITUICAO"

_DATE_FORMATS = (
    "%d/%m/%Y",
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
)


def _blank_to_none(value: Any) -> Any:
    """Converte string vazia/espacos em None (ausente não vira string vazia).

    Evita, por exemplo, que ids opcionais com constraint UNIQUE colidam
    em '' (id_lattes, orcid) e mantém o significado de ausente (AGENTS.md §3).
    """
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def _parse_date(value: Any) -> date | None:
    """Converte data da fonte (DD/MM/AAAA ou ISO, com ou sem hora) para date.

    Valores vazios/nulos permanecem None; formato desconhecido falha
    explicitamente (não há conversão silenciosa).
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise DatabaseError(f"Data inválida para o schema canônico: {value!r}")


class CanonicalLoader:
    """Carregador idempotente para as tabelas canônicas do backend.

    Cada método recebe um registro normalizado (dict) e retorna o
    identificador interno (id) resolvido ou criado.
    """

    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    # -----------------------------------------------------------------
    # Entidades principais
    # -----------------------------------------------------------------

    def upsert_territorio_identidade(
        self, record: dict[str, Any]
    ) -> int:
        """Insere ou retorna id de Território de Identidade.

        Identificador externo: `codigo`.
        """
        codigo = _blank_to_none(record.get("codigo"))
        nome = _blank_to_none(record.get("nome"))
        if not codigo or not nome:
            raise DatabaseError("Território sem código ou nome: não é possível carregar.")

        row = self.conn.execute(
            "SELECT id FROM territorio_identidade WHERE codigo = %s",
            (codigo,),
        ).fetchone()
        if row:
            return row["id"]

        row = self.conn.execute(
            "INSERT INTO territorio_identidade (nome, codigo) "
            "VALUES (%s, %s) RETURNING id",
            (nome, codigo),
        ).fetchone()
        logger.debug("Território inserido: %s (id=%s)", codigo, row["id"])
        return row["id"]

    def upsert_municipio(
        self, record: dict[str, Any], id_territorio: int | None = None
    ) -> int:
        """Insere ou retorna id de Município.

        Identificador externo: `codigo_ibge`.
        """
        codigo_ibge = _blank_to_none(record.get("codigo_ibge"))
        nome = _blank_to_none(record.get("nome"))
        if not codigo_ibge or not nome:
            raise DatabaseError(
                "Município sem código IBGE ou nome: não é possível carregar."
            )

        row = self.conn.execute(
            "SELECT id FROM municipio WHERE codigo_ibge = %s",
            (codigo_ibge,),
        ).fetchone()
        if row:
            return row["id"]

        row = self.conn.execute(
            "INSERT INTO municipio (codigo_ibge, nome, id_territorio_identidade) "
            "VALUES (%s, %s, %s) RETURNING id",
            (codigo_ibge, nome, id_territorio),
        ).fetchone()
        logger.debug("Município inserido: %s (id=%s)", codigo_ibge, row["id"])
        return row["id"]

    def upsert_instituicao(self, record: dict[str, Any]) -> int:
        """Insere ou retorna id de Instituição.

        Identificador externo: `sigla` (ou `nome` se sigla ausente).
        """
        nome = _blank_to_none(record.get("nome"))
        if not nome:
            raise DatabaseError("Instituição sem nome: não é possível carregar.")

        sigla = _blank_to_none(record.get("sigla")) or ""
        tipo = _blank_to_none(record.get("tipo"))
        natureza = _blank_to_none(record.get("natureza"))
        site = _blank_to_none(record.get("site"))

        # Tenta por sigla primeiro
        if sigla:
            row = self.conn.execute(
                "SELECT id FROM instituicao WHERE sigla = %s",
                (sigla,),
            ).fetchone()
            if row:
                return row["id"]

        # Fallback por nome
        row = self.conn.execute(
            "SELECT id FROM instituicao WHERE nome = %s AND sigla IS NULL",
            (nome,),
        ).fetchone()
        if row:
            return row["id"]

        row = self.conn.execute(
            "INSERT INTO instituicao (nome, sigla, tipo, natureza, site) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (nome, sigla if sigla else None, tipo, natureza, site),
        ).fetchone()
        logger.debug("Instituição inserida: %s (id=%s)", nome, row["id"])
        return row["id"]

    def upsert_nit(self, record: dict[str, Any], id_instituicao: int) -> int:
        """Insere ou retorna id de NIT.

        Identificador externo: `id_instituicao` (relação 1:1 no schema;
        a sigla/nome não são chaves únicas).
        """
        nome = _blank_to_none(record.get("nome"))
        if not nome:
            raise DatabaseError("NIT sem nome: não é possível carregar.")

        sigla = _blank_to_none(record.get("sigla"))
        site = _blank_to_none(record.get("site"))
        email = _blank_to_none(record.get("email"))
        situacao = _blank_to_none(record.get("situacao"))

        row = self.conn.execute(
            "SELECT id FROM nit WHERE id_instituicao = %s",
            (id_instituicao,),
        ).fetchone()
        if row:
            return row["id"]

        row = self.conn.execute(
            "INSERT INTO nit (id_instituicao, nome, sigla, site, email, situacao) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (
                id_instituicao,
                nome,
                sigla,
                site,
                email,
                situacao,
            ),
        ).fetchone()
        logger.debug("NIT inserido: %s (id=%s)", nome, row["id"])
        return row["id"]

    def upsert_pesquisador(self, record: dict[str, Any]) -> int:
        """Insere ou retorna id de Pesquisador.

        Identificador externo: `id_simcc` (ou `id_lattes`, ou `orcid`).
        """
        nome = _blank_to_none(record.get("nome"))
        if not nome:
            raise DatabaseError("Pesquisador sem nome: não é possível carregar.")

        id_simcc = _blank_to_none(record.get("id_simcc"))
        id_lattes = _blank_to_none(record.get("id_lattes"))
        orcid = _blank_to_none(record.get("orcid"))

        # Tenta por identificadores únicos disponíveis
        for lookup_col, lookup_val in (
            ("id_simcc", id_simcc),
            ("id_lattes", id_lattes),
            ("orcid", orcid),
        ):
            if lookup_val:
                row = self.conn.execute(
                    f"SELECT id FROM pesquisador WHERE {lookup_col} = %s",
                    (lookup_val,),
                ).fetchone()
                if row:
                    return row["id"]

        row = self.conn.execute(
            "INSERT INTO pesquisador (nome, id_simcc, id_lattes, orcid) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (nome, id_simcc, id_lattes, orcid),
        ).fetchone()
        logger.debug("Pesquisador inserido: %s (id=%s)", nome, row["id"])
        return row["id"]

    def upsert_pesquisador_instituicao(
        self, id_pesquisador: int, id_instituicao: int
    ) -> None:
        """Insere vínculo pesquisador-instituição se ainda não existir."""
        row = self.conn.execute(
            "SELECT 1 FROM pesquisador_instituicao "
            "WHERE id_pesquisador = %s AND id_instituicao = %s",
            (id_pesquisador, id_instituicao),
        ).fetchone()
        if row:
            return

        self.conn.execute(
            "INSERT INTO pesquisador_instituicao "
            "(id_pesquisador, id_instituicao, tipo_vinculo, data_inicio, data_fim) "
            "VALUES (%s, %s, NULL, NULL, NULL)",
            (id_pesquisador, id_instituicao),
        )
        logger.debug(
            "Vínculo pesquisador-instituição inserido: %s -> %s",
            id_pesquisador,
            id_instituicao,
        )

    def upsert_propriedade_intelectual(
        self, record: dict[str, Any]
    ) -> int:
        """Insere ou retorna id de Propriedade Intelectual.

        Identificador externo: `identificador_badepi`.
        """
        identificador_badepi = _blank_to_none(record.get("identificador_badepi"))
        tipo_pi = _blank_to_none(record.get("tipo_pi"))
        if not identificador_badepi:
            raise DatabaseError(
                "PI sem identificador BADEPI: não é possível carregar."
            )
        if not tipo_pi:
            raise DatabaseError("PI sem tipo_pi: não é possível carregar.")

        row = self.conn.execute(
            "SELECT id FROM propriedade_intelectual "
            "WHERE identificador_badepi = %s",
            (identificador_badepi,),
        ).fetchone()
        if row:
            return row["id"]

        row = self.conn.execute(
            "INSERT INTO propriedade_intelectual "
            "(identificador_badepi, titulo, tipo_pi, numero_processo, "
            "data_deposito, data_publicacao, situacao, data_atualizacao_fonte) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                identificador_badepi,
                _blank_to_none(record.get("titulo")),
                tipo_pi,
                _blank_to_none(record.get("numero_processo")),
                _parse_date(record.get("data_deposito")),
                _parse_date(record.get("data_publicacao")),
                _blank_to_none(record.get("situacao")),
                _parse_date(record.get("data_atualizacao_fonte")),
            ),
        ).fetchone()
        logger.debug(
            "PI inserida: %s (id=%s)", identificador_badepi, row["id"]
        )
        return row["id"]

    def upsert_pi_instituicao(
        self, id_pi: int, id_instituicao: int, papel: str
    ) -> None:
        """Insere relação PI-Instituição se ainda não existir."""
        papel = _blank_to_none(papel) or "titular"

        row = self.conn.execute(
            "SELECT 1 FROM pi_instituicao "
            "WHERE id_propriedade_intelectual = %s "
            "AND id_instituicao = %s AND papel = %s",
            (id_pi, id_instituicao, papel),
        ).fetchone()
        if row:
            return

        self.conn.execute(
            "INSERT INTO pi_instituicao "
            "(id_propriedade_intelectual, id_instituicao, papel) "
            "VALUES (%s, %s, %s)",
            (id_pi, id_instituicao, papel),
        )
        logger.debug(
            "Relação PI-Instituição inserida: pi=%s inst=%s papel=%s",
            id_pi,
            id_instituicao,
            papel,
        )

    def upsert_pi_pesquisador(
        self,
        id_pi: int,
        nome_inventor: str,
        id_pesquisador: int | None = None,
        papel: str | None = None,
        ordem: int | None = None,
    ) -> None:
        """Insere relação PI-Pesquisador se ainda não existir."""
        nome_inventor = _blank_to_none(nome_inventor)
        if not nome_inventor:
            raise DatabaseError("PI sem nome do inventor: não é possível carregar.")

        row = self.conn.execute(
            "SELECT 1 FROM pi_pesquisador "
            "WHERE id_propriedade_intelectual = %s AND nome_inventor = %s",
            (id_pi, nome_inventor),
        ).fetchone()
        if row:
            return

        self.conn.execute(
            "INSERT INTO pi_pesquisador "
            "(id_propriedade_intelectual, id_pesquisador, nome_inventor, papel, ordem) "
            "VALUES (%s, %s, %s, %s, %s)",
            (id_pi, id_pesquisador, nome_inventor, _blank_to_none(papel), ordem),
        )
        logger.debug(
            "Relação PI-Pesquisador inserida: pi=%s inventor=%s",
            id_pi,
            nome_inventor,
        )

    def upsert_instituicao_municipio(
        self, id_instituicao: int, id_municipio: int
    ) -> None:
        """Insere relação Instituição-Município se ainda não existir."""
        row = self.conn.execute(
            "SELECT 1 FROM instituicao_municipio "
            "WHERE id_instituicao = %s AND id_municipio = %s "
            "AND tipo_localizacao = %s",
            (id_instituicao, id_municipio, DEFAULT_TIPO_LOCALIZACAO),
        ).fetchone()
        if row:
            return

        self.conn.execute(
            "INSERT INTO instituicao_municipio "
            "(id_instituicao, id_municipio, tipo_localizacao) "
            "VALUES (%s, %s, %s)",
            (id_instituicao, id_municipio, DEFAULT_TIPO_LOCALIZACAO),
        )
        logger.debug(
            "Relação Instituição-Município inserida: %s -> %s",
            id_instituicao,
            id_municipio,
        )

    def upsert_nit_propriedade_intelectual(
        self,
        id_nit: int,
        id_pi: int,
        metodo_identificacao: str = DEFAULT_METODO_IDENTIFICACAO,
    ) -> None:
        """Insere candidato NIT-PI se ainda não existir."""
        row = self.conn.execute(
            "SELECT 1 FROM nit_propriedade_intelectual "
            "WHERE id_nit = %s AND id_propriedade_intelectual = %s",
            (id_nit, id_pi),
        ).fetchone()
        if row:
            return

        self.conn.execute(
            "INSERT INTO nit_propriedade_intelectual "
            "(id_nit, id_propriedade_intelectual, status_validacao, "
            "metodo_identificacao) VALUES (%s, %s, %s, %s)",
            (
                id_nit,
                id_pi,
                DEFAULT_STATUS_VALIDACAO,
                metodo_identificacao,
            ),
        )
        logger.debug(
            "Candidato NIT-PI inserido: nit=%s pi=%s metodo=%s",
            id_nit,
            id_pi,
            metodo_identificacao,
        )

    # -----------------------------------------------------------------
    # Carga orquestrada por entidade
    # -----------------------------------------------------------------

    def load_territorios(
        self, registros: list[dict[str, Any]]
    ) -> dict[str, int]:
        """Carrega territórios. Retorna mapeamento codigo → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            record = {
                "nome": r.get("nometerrritorioidentidade"),
                "codigo": r.get("codigoterritorioidentidade"),
            }
            if not record["codigo"]:
                continue
            mapa[record["codigo"]] = self.upsert_territorio_identidade(record)
        logger.info("Territórios carregados: %d", len(mapa))
        return mapa

    def load_municipios(
        self, registros: list[dict[str, Any]], mapa_territorios: dict[str, int]
    ) -> dict[str, int]:
        """Carrega municípios. Retorna mapeamento codigo_ibge → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            codigo_ibge = r.get("codigomunicipio")
            if not codigo_ibge:
                continue
            id_territorio = mapa_territorios.get(
                r.get("codigoterritorioidentidade")
            )
            record = {
                "codigo_ibge": codigo_ibge,
                "nome": r.get("nomemunicipio"),
            }
            mapa[codigo_ibge] = self.upsert_municipio(
                record, id_territorio=id_territorio
            )
        logger.info("Municípios carregados: %d", len(mapa))
        return mapa

    def load_instituicoes(
        self, registros: list[dict[str, Any]]
    ) -> dict[str, int]:
        """Carrega instituições. Retorna mapeamento sigla → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            record = {
                "nome": r.get("instituicao_nome"),
                "sigla": r.get("instituicao_sigla"),
                "tipo": r.get("instituicao_tipo"),
                "natureza": r.get("instituicao_natureza"),
                "site": r.get("instituicao_site"),
            }
            if not record["nome"]:
                continue
            mapa[record["sigla"] or record["nome"]] = self.upsert_instituicao(
                record
            )
        logger.info("Instituições carregadas: %d", len(mapa))
        return mapa

    def load_nits(
        self,
        registros: list[dict[str, Any]],
        mapa_instituicoes: dict[str, int],
    ) -> dict[str, int]:
        """Carrega NITs. Retorna mapeamento (sigla_instituicao, nome_nit) → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            nome_nit = r.get("nit_nome")
            if not nome_nit:
                continue
            sigla_inst = r.get("instituicao_sigla") or r.get(
                "instituicao_nome"
            )
            id_instituicao = mapa_instituicoes.get(sigla_inst)
            if id_instituicao is None:
                logger.warning(
                    "NIT %s sem instituição resolvida: ignorado.", nome_nit
                )
                continue
            record = {
                "nome": nome_nit,
                "sigla": r.get("nit_sigla"),
                "site": r.get("nit_site"),
                "email": r.get("nit_email"),
                "situacao": r.get("nit_situacao"),
            }
            mapa[(sigla_inst, nome_nit)] = self.upsert_nit(record, id_instituicao)
        logger.info("NITs carregados: %d", len(mapa))
        return mapa

    def load_pesquisadores(
        self, registros: list[dict[str, Any]]
    ) -> dict[str, int]:
        """Carrega pesquisadores. Retorna mapeamento id_simcc → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            record = {
                "nome": r.get("pesquisador_nome"),
                "id_simcc": r.get("id_simcc"),
                "id_lattes": r.get("id_lattes"),
                "orcid": r.get("orcid"),
            }
            if not record["nome"]:
                continue
            lookup = record["id_simcc"] or record["id_lattes"] or record["orcid"]
            if not lookup:
                logger.warning(
                    "Pesquisador %s sem identificador: ignorado.",
                    record["nome"],
                )
                continue
            mapa[lookup] = self.upsert_pesquisador(record)
        logger.info("Pesquisadores carregados: %d", len(mapa))
        return mapa

    def load_vinculos_pesquisador_instituicao(
        self,
        registros: list[dict[str, Any]],
        mapa_pesquisadores: dict[str, int],
        mapa_instituicoes: dict[str, int],
    ) -> int:
        """Carrega vínculos pesquisador-instituição. Retorna contagem."""
        count = 0
        for r in registros:
            lookup = (
                r.get("id_simcc")
                or r.get("id_lattes")
                or r.get("orcid")
            )
            id_pesquisador = mapa_pesquisadores.get(lookup) if lookup else None
            sigla_inst = r.get("instituicao_sigla") or r.get(
                "instituicao_nome"
            )
            id_instituicao = mapa_instituicoes.get(sigla_inst)
            if id_pesquisador is None or id_instituicao is None:
                continue
            self.upsert_pesquisador_instituicao(id_pesquisador, id_instituicao)
            count += 1
        logger.info("Vínculos pesquisador-instituição carregados: %d", count)
        return count

    def load_pis(
        self, registros: list[dict[str, Any]]
    ) -> dict[str, int]:
        """Carrega PIs. Retorna mapeamento identificador_badepi → id."""
        mapa: dict[str, int] = {}
        for r in registros:
            identificador = r.get("identificador_badepi")
            if not identificador:
                continue
            mapa[identificador] = self.upsert_propriedade_intelectual(r)
        logger.info("PIs carregadas: %d", len(mapa))
        return mapa

    def load_pi_instituicoes(
        self,
        registros: list[dict[str, Any]],
        mapa_pis: dict[str, int],
        mapa_instituicoes: dict[str, int],
    ) -> int:
        """Carrega relações PI-Instituição. Retorna contagem."""
        count = 0
        for r in registros:
            identificador = r.get("identificador_badepi")
            id_pi = mapa_pis.get(identificador)
            if id_pi is None:
                continue
            for inst in r.get("instituicoes", []) or []:
                sigla_inst = inst.get("instituicao_sigla")
                id_instituicao = mapa_instituicoes.get(sigla_inst)
                if id_instituicao is None:
                    continue
                self.upsert_pi_instituicao(
                    id_pi, id_instituicao, inst.get("papel") or "titular"
                )
                count += 1
        logger.info("Relações PI-Instituição carregadas: %d", count)
        return count

    def load_pi_pesquisadores(
        self,
        registros: list[dict[str, Any]],
        mapa_pis: dict[str, int],
    ) -> int:
        """Carrega relações PI-Pesquisador. Retorna contagem.

        Decisão do MVP: `id_pesquisador` permanece NULL. A BADEPI só
        fornece o nome do inventor e a correspondência por nome não é
        evidência suficiente para vínculo (AGENTS.md §3). O nome é
        preservado em `nome_inventor`.
        """
        count = 0
        for r in registros:
            identificador = r.get("identificador_badepi")
            id_pi = mapa_pis.get(identificador)
            if id_pi is None:
                continue
            for inventor in r.get("inventores", []) or []:
                self.upsert_pi_pesquisador(
                    id_pi, inventor, id_pesquisador=None
                )
                count += 1
        logger.info("Relações PI-Pesquisador carregadas: %d", count)
        return count

    def load_instituicoes_municipios(
        self,
        registros: list[dict[str, Any]],
        mapa_instituicoes: dict[str, int],
        mapa_municipios: dict[str, int],
    ) -> int:
        """Carrega relações Instituição-Município. Retorna contagem."""
        count = 0
        for r in registros:
            sigla_inst = r.get("instituicao_sigla") or r.get(
                "instituicao_nome"
            )
            id_instituicao = mapa_instituicoes.get(sigla_inst)
            codigo_ibge = r.get("codigomunicipio")
            id_municipio = mapa_municipios.get(codigo_ibge) if codigo_ibge else None
            if id_instituicao is None or id_municipio is None:
                continue
            self.upsert_instituicao_municipio(id_instituicao, id_municipio)
            count += 1
        logger.info("Relações Instituição-Município carregadas: %d", count)
        return count

    def load_nit_pis(
        self,
        registros_nit: list[dict[str, Any]],
        registros_pi: list[dict[str, Any]],
        mapa_nits: dict[str, int],
        mapa_pis: dict[str, int],
        mapa_instituicoes: dict[str, int],
    ) -> int:
        """Cria candidatos NIT-PI por vínculo institucional.

        Regra: para cada PI vinculada a uma instituição com NIT, cria
        candidato com status PENDENTE e método VINCULO_INSTITUICAO.
        """
        count = 0
        # Índice: sigla_instituição → id_nit
        nits_por_inst: dict[str, int] = {}
        for r in registros_nit:
            nome_nit = r.get("nit_nome")
            if not nome_nit:
                continue
            sigla_inst = r.get("instituicao_sigla") or r.get(
                "instituicao_nome"
            )
            if sigla_inst not in nits_por_inst:
                id_nit = mapa_nits.get((sigla_inst, nome_nit))
                if id_nit is not None:
                    nits_por_inst[sigla_inst] = id_nit

        for r in registros_pi:
            identificador = r.get("identificador_badepi")
            id_pi = mapa_pis.get(identificador)
            if id_pi is None:
                continue
            for inst in r.get("instituicoes", []) or []:
                sigla_inst = inst.get("instituicao_sigla")
                id_nit = nits_por_inst.get(sigla_inst)
                if id_nit is None:
                    continue
                self.upsert_nit_propriedade_intelectual(
                    id_nit, id_pi,
                    metodo_identificacao=DEFAULT_METODO_IDENTIFICACAO,
                )
                count += 1
        logger.info("Candidatos NIT-PI carregados: %d", count)
        return count

    # -----------------------------------------------------------------
    # Execução completa
    # -----------------------------------------------------------------

    def carregar_tudo(
        self,
        registros_territorios: list[dict[str, Any]],
        registros_municipios: list[dict[str, Any]],
        registros_instituicoes: list[dict[str, Any]],
        registros_nits: list[dict[str, Any]],
        registros_pesquisadores: list[dict[str, Any]],
        registros_pis: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Executa a carga completa em ordem, dentro de uma transação.

        Retorna contagens por entidade.
        """
        contagens: dict[str, int] = {}

        with transaction(self.conn):
            mapa_territorios = self.load_territorios(registros_territorios)
            contagens["territorios"] = len(mapa_territorios)

            mapa_municipios = self.load_municipios(
                registros_municipios, mapa_territorios
            )
            contagens["municipios"] = len(mapa_municipios)

            mapa_instituicoes = self.load_instituicoes(registros_instituicoes)
            contagens["instituicoes"] = len(mapa_instituicoes)

            mapa_nits = self.load_nits(registros_nits, mapa_instituicoes)
            contagens["nits"] = len(mapa_nits)

            mapa_pesquisadores = self.load_pesquisadores(
                registros_pesquisadores
            )
            contagens["pesquisadores"] = len(mapa_pesquisadores)

            contagens["vinculos_pesquisador_instituicao"] = (
                self.load_vinculos_pesquisador_instituicao(
                    registros_pesquisadores,
                    mapa_pesquisadores,
                    mapa_instituicoes,
                )
            )

            mapa_pis = self.load_pis(registros_pis)
            contagens["pis"] = len(mapa_pis)

            contagens["pi_instituicoes"] = self.load_pi_instituicoes(
                registros_pis, mapa_pis, mapa_instituicoes
            )

            contagens["pi_pesquisadores"] = self.load_pi_pesquisadores(
                registros_pis, mapa_pis
            )

            contagens["instituicoes_municipios"] = (
                self.load_instituicoes_municipios(
                    registros_instituicoes,
                    mapa_instituicoes,
                    mapa_municipios,
                )
            )

            contagens["nit_pis"] = self.load_nit_pis(
                registros_nits,
                registros_pis,
                mapa_nits,
                mapa_pis,
                mapa_instituicoes,
            )

        logger.info("Carga canônica concluída: %s", contagens)
        return contagens
