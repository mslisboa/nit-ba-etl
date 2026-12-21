# nit-ba-etl

ETL do módulo de integração estadual dos NITs da Bahia, componente do Observatório de CT&I da Bahia.

Obtém dados de fontes distintas (DATANIT, relatórios dos NITs, fontes institucionais, Observatório/SIMCC, BADEPI, dados territoriais), realiza tratamento e padronização, valida e carrega no PostgreSQL compartilhado com o backend.

- Escopo detalhado: [AGENTS.md](AGENTS.md)
- Arquitetura: [docs/architecture.md](docs/architecture.md)
- Modelo de dados: [docs/data-model.md](docs/data-model.md)
- Fontes de dados: [docs/sources.md](docs/sources.md)

## Status atual

Esqueleto mínimo do repositório, destinado à configuração da orquestração no `nit-ba-infra`.

- ✅ Configuração, logging, exceções (architecture.md §10)
- ✅ Conexão ao PostgreSQL com transação/rollback
- ✅ Schema de staging (`staging.import_batch`, `staging.raw_records`)
- ✅ Procedência por lote de importação
- ✅ Pipeline `territorios` — primeira fonte real: municípios e Territórios de Identidade via SEI/Geoportal (docs/sources.md §8)
- ✅ Pipeline `nit` — NITs e Instituições via DATANIT + curadoria manual (docs/sources.md §3)
- ✅ Pipeline `pesquisadores` — pesquisadores via SIMCC (docs/sources.md §5)
- ✅ Pipeline `badepi` — Propriedade Intelectual via CSVs do INPI (docs/sources.md §6)
- ✅ Pipeline `canonical` — carga das tabelas canônicas do backend a partir do staging (docs/mapping.md)
- ✅ Pipeline stub de demonstração (`demo`)
- ✅ Dockerfile para execução pontual
- ⚠️ Execução real da carga canônica depende de privilégios do usuário do ETL nas tabelas canônicas (`SELECT`/`INSERT`/`UPDATE` e sequences)

## Estrutura

```
src/
├── common/        # config, database, logging, exceptions
├── extract/       # extração por fonte
├── transform/     # transformação por entidade
├── validate/      # validação (vazio)
├── load/          # staging, canonical, provenance
├── pipelines/     # pipelines executáveis (territorios, nit, pesquisadores, badepi, canonical, demo)
└── main.py        # CLI: python -m src.main <pipeline>
```

## Desenvolvimento

Requisitos: Python 3.12+ e PostgreSQL acessível.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt    # runtime + dev
# ou, apenas runtime:
.venv/bin/pip install -r requirements.txt && \
.venv/bin/pip install --no-deps -e .

cp .env.example .env   # ajuste ETL_DATABASE_DSN
```

A fonte única de dependências é `requirements.txt` (runtime) e `requirements-dev.txt` (dev). O `pyproject.toml` permanece apenas para empacotamento e configuração do pytest.

Execução de um pipeline a partir da raiz do repositório:

```bash
ETL_DATABASE_DSN="postgresql://etl:senha@localhost:5432/nitba" \
.venv/bin/python -m src.main demo
```

O pipeline `demo` lê um CSV sintético em `data/raw/demo/` e exercita o ciclo extract → transform → validate → load (staging). É um stub para validação da infraestrutura e modelo de organização dos pipelines reais.

O pipeline `territorios` extrai a referência geográfica (municípios e Territórios de Identidade) do serviço REST da SEI/Geoportal e grava os registros brutos em staging com o período de referência `2018-10-29`:

```bash
ETL_DATABASE_DSN="postgresql://etl:senha@localhost:5432/nitba" \
.venv/bin/python -m src.main territorios
```

O pipeline `nit` extrai NITs e Instituições da DATANIT (UF=BA) complementados pelo CSV curado em `data/raw/nit/manual_nits.csv`, gravando dois lotes (source_system `datanit` e `curadoria_manual`):

```bash
ETL_DATABASE_DSN="postgresql://etl:senha@localhost:5432/nitba" \
.venv/bin/python -m src.main nit
```

Após executar os pipelines de extração (`territorios`, `nit`, `pesquisadores` e `badepi`), o pipeline `canonical` lê os lotes concluídos do staging e carrega as tabelas canônicas do backend:

```bash
ETL_DATABASE_DSN="postgresql://etl:senha@localhost:5432/nitba" \
.venv/bin/python -m src.main canonical
```

A carga canônica é idempotente: reexecuções não duplicam registros. Consulte `docs/mapping.md` para o mapeamento completo e as decisões do MVP.

## Configuração

| Variável | Obrigatória | Descrição |
|---|---|---|
| `ETL_DATABASE_DSN` | sim | DSN do PostgreSQL com usuário do ETL e permissões limitadas |
| `ETL_LOG_LEVEL` | não | `DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL` (default `INFO`) |
| `ETL_DATA_DIR` | não | Base de dados; default `<cwd>/data` (`/app/data` no container) |
| `ETL_SIMCC_BASE_URL` | não | URL base da API do SIMCC (default `https://observatoriocti.secti.ba.gov.br/simcc/api`) |
| `ETL_SIMCC_PAGE_SIZE` | não | Tamanho de página de pesquisadores do SIMCC (1–500; default `100`) |

## Docker

```bash
docker build -t nit-ba-etl .
docker run --rm \
  -e ETL_DATABASE_DSN="postgresql://etl:senha@host:5432/nitba" \
  -v ./data:/app/data \
  nit-ba-etl demo --ref-period 2026
```

Execução pontual (run-to-completion), sem serviço contínuo (architecture.md §11). Arquivos brutos **não entram na imagem**; são montados como volume pelo `nit-ba-infra`.

### Parâmetros de orquestração (para o nit-ba-infra)

- Serviço: execução de pipeline por `docker run`, sem restart contínuo;
- `ENTRYPOINT`: `python -m src.main`; argumentos: `<pipeline> [--ref-period AAAA]`;
- Códigos de saída: `0` sucesso; `1` falha de pipeline; `2` falha de configuração;
- Volumes: `/app/data` (raw/externos);
- Rede: mesma rede do serviço PostgreSQL do módulo;

## Testes

```bash
.venv/bin/pytest
```

Os testes não usam dados reais restritos; fixtures são sintéticas e anonimizadas (architecture.md §12).

- Unitários (150): executam sem banco e sem rede — `pytest` por padrão;
- Integração (14): exigem PostgreSQL de teste e são **pulados** por default; para executá-los:

```bash
ETL_DATABASE_DSN_TEST="postgresql://etl:senha@localhost:5432/etl_teste" .venv/bin/pytest -m integration
```

## Pendências (ver docs/)

- Fonte institucional definitiva a definir;
- Grants do usuário do ETL nas tabelas/sequences canônicas (infra/backend);
- Estrutura real das fontes (DATANIT, SIMCC, BADEPI, relatórios, territórios) a inspecionar;
- Sincronização de `staging.import_batch` com a tabela canônica `LOTE_IMPORTACAO`.
