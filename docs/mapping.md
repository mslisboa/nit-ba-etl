# Mapeamento de dados — ETL → Canônico

Este documento registra o mapeamento campo a campo entre os registros
normalizados pelo ETL (transform) e o schema canônico do backend
(migração Alembic `e556ea815406`, `nit-ba-backend/migrations/versions/`).

O objetivo é orientar a implementação de `src/load/canonical.py` e
servir de referência para revisão com o time do backend.

## 1. Ordem de carga

Devido às chaves estrangeiras, a carga deve seguir esta ordem:

1. `territorio_identidade`
2. `municipio` (pode ficar com `id_territorio_identidade` NULL durante
   preparação; NOT NULL após validação da referência territorial)
3. `instituicao`
4. `nit` (requer `id_instituicao` resolvido)
5. `pesquisador`
6. `pesquisador_instituicao` (requer `id_pesquisador` e `id_instituicao`)
7. `propriedade_intelectual`
8. `pi_instituicao` (requer `id_propriedade_intelectual` e `id_instituicao`)
9. `pi_pesquisador` (requer `id_propriedade_intelectual`; `id_pesquisador`
   pode ser NULL)
10. `instituicao_municipio` (requer `id_instituicao` e `id_municipio`; sem carga no MVP — decisão de 21/12/2026)
11. `nit_propriedade_intelectual` (requer `id_nit` e `id_propriedade_intelectual`)

## 2. Mapeamento campo a campo

### 2.1 Território de Identidade

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco (autoincremento) |
| `nome` | VARCHAR(150) | `nometerrritorioidentidade` | Sim | Normalizado (trim) |
| `codigo` | VARCHAR(30) UNIQUE | `codigoterritorioidentidade` | Não | Normalizado (trim, 2 dígitos) |

Identificador externo para upsert: `codigo`.

### 2.2 Município

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `codigo_ibge` | CHAR(7) UNIQUE | `codigomunicipio` | Sim | Normalizado (7 dígitos, inicia em 29) |
| `nome` | VARCHAR(150) | `nomemunicipio` | Sim | Normalizado (trim) |
| `id_territorio_identidade` | BIGINT FK | — | Não (NOT NULL após validação) | Resolvido via JOIN com `territorio_identidade` |

Identificador externo para upsert: `codigo_ibge`.

### 2.3 Instituição

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `nome` | VARCHAR(250) | `instituicao_nome` | Sim | Normalizado (trim) |
| `sigla` | VARCHAR(50) | `instituicao_sigla` | Não | Normalizado (trim) |
| `tipo` | VARCHAR(80) | `instituicao_tipo` | Não | Não vem da fonte → NULL |
| `natureza` | VARCHAR(40) | `instituicao_natureza` | Não | Normalizado (trim) |
| `site` | TEXT | `instituicao_site` | Não | Normalizado (trim) |

Identificador externo para upsert: `sigla` (ou `nome` se sigla ausente).

### 2.4 NIT

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `id_instituicao` | BIGINT FK, NOT NULL, UNIQUE | — | Sim | Resolvido via instituição |
| `nome` | VARCHAR(250) | `nit_nome` | Sim | Normalizado (trim) |
| `sigla` | VARCHAR(50) | `nit_sigla` | Não | Não vem da fonte → NULL |
| `site` | TEXT | `nit_site` | Não | Normalizado (trim) |
| `email` | VARCHAR(255) | — | Não | Não vem da fonte → NULL |
| `situacao` | VARCHAR(40) | — | Não | Não vem da fonte → NULL |

Identificador externo para upsert: `id_instituicao` (relação 1:1 no schema).

### 2.5 Pesquisador

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `nome` | VARCHAR(250) | `pesquisador_nome` | Sim | Normalizado (trim) |
| `id_simcc` | VARCHAR(100) UNIQUE | `id_simcc` | Não | Normalizado (trim) |
| `id_lattes` | VARCHAR(50) UNIQUE | `id_lattes` | Não | Normalizado (trim) |
| `orcid` | VARCHAR(30) UNIQUE | `orcid` | Não | Normalizado (trim) |

Identificador externo para upsert: `id_simcc` (ou `id_lattes`, ou `orcid`). Valores vazios são convertidos para NULL (nunca `''`, para não colidir com as constraints UNIQUE).

### 2.6 Pesquisador → Instituição (vínculo)

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id_pesquisador` | BIGINT PK, FK | — | Sim | Resolvido via pesquisador |
| `id_instituicao` | BIGINT PK, FK | `instituicao_sigla` / `instituicao_nome` | Sim | Resolvido via instituição |
| `tipo_vinculo` | VARCHAR(80) | — | Não | Não vem da fonte → NULL |
| `data_inicio` | DATE | — | Não | Não vem da fonte → NULL |
| `data_fim` | DATE | — | Não | Não vem da fonte → NULL |

CHECK: `data_fim IS NULL OR data_inicio IS NULL OR data_fim >= data_inicio`.

### 2.7 Propriedade Intelectual

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `identificador_badepi` | VARCHAR(100) NOT NULL UNIQUE | `identificador_badepi` | Sim | Normalizado (trim) |
| `titulo` | TEXT | `titulo` | Não | Normalizado (trim) |
| `tipo_pi` | VARCHAR(60) NOT NULL | `tipo_pi` | Sim | Classificação da fonte |
| `numero_processo` | VARCHAR(80) | `numero_processo` | Não | Normalizado (trim) |
| `data_deposito` | DATE | `data_deposito` | Não | Converter `DD/MM/AAAA` ou ISO (com/sem hora) → DATE |
| `data_publicacao` | DATE | `data_publicacao` | Não | Converter string → DATE |
| `situacao` | VARCHAR(100) | `situacao` | Não | Normalizado (trim) |
| `data_atualizacao_fonte` | DATE | `data_atualizacao_fonte` | Não | Converter string → DATE |

Identificador externo para upsert: `identificador_badepi`.

### 2.8 PI → Instituição

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id_propriedade_intelectual` | BIGINT PK, FK | — | Sim | Resolvido via PI |
| `id_instituicao` | BIGINT PK, FK | — | Sim | Resolvido via instituição (depositante) |
| `papel` | VARCHAR(50) PK, NOT NULL | `papel` (BADEPI) | Sim | Classificação da fonte (ex: depositante) |

### 2.9 PI → Pesquisador

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id` | BIGINT PK | — | Sim | Gerado pelo banco |
| `id_propriedade_intelectual` | BIGINT FK, NOT NULL | — | Sim | Resolvido via PI |
| `id_pesquisador` | BIGINT FK | — | Não | Sempre NULL no MVP (sem correspondência por nome) |
| `nome_inventor` | VARCHAR(250) NOT NULL | `nome_inventor` | Sim | Normalizado (trim) |
| `papel` | VARCHAR(50) | `papel` | Não | Classificação da fonte (ex: inventor) |
| `ordem` | SMALLINT | `ordem` | Não | Não vem da fonte → NULL |

Regra: não duplicar PI por participante; usar tabela associativa. Decisão do MVP: `id_pesquisador` permanece NULL, pois o nome do inventor não é evidência suficiente para vínculo (AGENTS.md §3).

### 2.10 Instituição → Município

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id_instituicao` | BIGINT PK, FK | — | Sim | Resolvido via instituição |
| `id_municipio` | BIGINT PK, FK | — | Sim | Resolvido via município |
| `tipo_localizacao` | VARCHAR(30) PK, NOT NULL | — | Sim | Valor fixo: `SEDE` |

Decisão do MVP: sem carga por ora (as fontes atuais não fornecem o município da instituição de forma estruturada).

### 2.11 NIT → Propriedade Intelectual (candidato)

| Campo canônico | Tipo | Fonte ETL | Obrigatório | Regra de transformação |
|---|---|---|---|---|
| `id_nit` | BIGINT PK, FK | — | Sim | Resolvido via NIT |
| `id_propriedade_intelectual` | BIGINT PK, FK | — | Sim | Resolvido via PI |
| `status_validacao` | VARCHAR(30) NOT NULL | Constante | Sim | `PENDENTE` |
| `metodo_identificacao` | VARCHAR(40) NOT NULL | Constante | Sim | `VINCULO_INSTITUICAO` (ou `VINCULO_PESQUISADOR`) |
| `metodo_validacao` | VARCHAR(40) | NULL | Não | NULL |
| `data_identificacao` | TIMESTAMPTZ NOT NULL | `now()` | Sim | `server_default` do banco |
| `data_validacao` | TIMESTAMPTZ | NULL | Não | NULL |
| `referencia_evidencia` | TEXT | NULL | Não | NULL |
| `observacao` | TEXT | NULL | Não | NULL |

CHECK: `status_validacao IN ('PENDENTE', 'CONFIRMADA', 'NAO_CONFIRMADA', 'INCONCLUSIVA')`.
CHECK: `metodo_identificacao IN ('VINCULO_PESQUISADOR', 'NOME_INVENTOR', 'VINCULO_INSTITUICAO')`.
CHECK: `metodo_validacao IS NULL OR metodo_validacao IN ('RELATORIO_NIT', 'VALIDACAO_MANUAL')`.
CHECK: se `status_validacao IN ('CONFIRMADA', 'NAO_CONFIRMADA')` então `metodo_validacao` e `data_validacao` preenchidos.

## 3. Estratégia de idempotência

- Cada entidade pode ser identificada por um **identificador externo** (coluna acima).
- Execuções repetidas devem fazer **upsert** pelo identificador externo, nunca duplicar (o `CanonicalLoader` faz SELECT antes de INSERT).
- Relacionamentos (tabelas associativas) também são idempotentes: PK composta impede duplicatas.
- Não há tabela `lote_importacao` no canônico (simplificação do MVP). A procedência fica em `staging.import_batch` / `staging.raw_records` (ETL) e nos campos de procedência das entidades (quando aplicável).

## 4. Valores ausentes

Diferenciar (AGENTS.md §3):
- Zero: ausência confirmada pela fonte.
- Não informado: informação não apresentada.
- Não disponível: informação não obtida.
- Não aplicável: campo que não se aplica ao registro.

Não preencher ausentes com zero. Campos não fornecidos pela fonte permanecem NULL.

## 5. Registros pendentes

Se uma instituição de NIT não puder ser identificada com segurança, o NIT permanece pendente de validação (não carregado no canônico até a identificação).


## 6. Pipeline `canonical`

O pipeline `canonical` consome apenas lotes concluídos do staging
(`staging.import_batch.status = 'completed'`), agrupados por
`source_system`:

| Fonte (`source_system`) | Entidades geradas |
|---|---|
| `sei_geoportal` | `territorio_identidade`, `municipio` |
| `datanit` + `curadoria_manual` | `instituicao`, `nit` |
| `simcc` | `pesquisador`, `pesquisador_instituicao` |
| `badepi` | `propriedade_intelectual`, `pi_instituicao`, `pi_pesquisador`, `nit_propriedade_intelectual` |

Os payloads brutos são transformados e validados novamente com as mesmas
funções dos pipelines de extração; apenas os registros válidos seguem para
a carga. A carga completa ocorre em uma única transação via
`CanonicalLoader.carregar_tudo` (`src/load/canonical.py`), com rollback em
qualquer falha.

Reexecuções são idempotentes: registros já existentes são resolvidos por
identificador externo e relações já existentes não são inseridas novamente.
O pipeline não cria novo lote em `staging`; a procedência é a dos lotes
concluídos consumidos.
