# Modelo de Dados — ETL

## 1. Objetivo

Este documento descreve o modelo conceitual de dados utilizado pelo módulo de integração estadual dos NITs da Bahia, com foco nas necessidades dos processos de ETL.

O objetivo é estabelecer as entidades, atributos, relacionamentos, cardinalidades e regras de integração que devem orientar a transformação e a carga dos dados no PostgreSQL.

Este documento representa o modelo de referência do ETL e deve ser mantido **alinhado ao modelo canônico do backend** (`nit-ba-backend/docs/data-model.md`), que é o contrato físico. Em caso de divergência, o modelo do backend prevalece e este documento deve ser atualizado.

A implementação física das tabelas e suas migrações são responsabilidade do repositório `nit-ba-backend`.

O ETL deve respeitar os contratos definidos pelo backend.

## 2. Escopo do modelo

O modelo contempla as seguintes dimensões (versão simplificada do MVP):

- NITs;
- Instituições/ICTs;
- Pesquisadores e seus vínculos institucionais;
- Propriedade Intelectual e seus participantes;
- Associação validável entre NIT e Propriedade Intelectual;
- Municípios;
- Territórios de Identidade;
- Presença de instituições em municípios.

Não fazem parte do modelo atual:

- Transferência de Tecnologia;
- Contratos e licenciamentos;
- PROFNIT;
- Incubadoras e parques tecnológicos;
- Anúncios e eventos;
- Equipe dos NITs;
- Unidades institucionais detalhadas (campi, endereços e estrutura interna).

Essas dimensões poderão ser incorporadas futuramente.

### 2.1 Simplificações em relação a versões anteriores

- A tabela `unidade_institucional` não é utilizada. A presença de uma instituição em um município é representada por `instituicao_municipio`.
- A instituição não mantém `id_municipio_sede`, `descricao`, `criado_em` nem `atualizado_em`.
- O NIT não mantém `id_municipio` nem `descricao`.
- O pesquisador não mantém `area_atuacao`.
- A Propriedade Intelectual não possui `id_nit` nem `descricao`. A relação com o NIT é explicitada e validada em `nit_propriedade_intelectual`.
- As tabelas de procedência por lote (`fonte_dados` e `lote_importacao`) **não fazem parte** desta simplificação. A procedência é preservada pelos campos `identificador_badepi`, `data_atualizacao_fonte` e `referencia_evidencia`, além do staging do ETL.

## 3. Entidades principais

### 3.1 NIT

Representa um Núcleo de Inovação Tecnológica identificado no estado da Bahia.

Atributos conceituais (contrato backend, tabela `nit`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| id_instituicao | Instituição relacionada (FK, NOT NULL, UNIQUE) |
| nome | Nome oficial |
| sigla | Sigla, quando existente |
| site | Site institucional |
| email | Contato institucional público |
| situacao | Situação do NIT |

Cada NIT deve estar associado a exatamente uma instituição.

A instituição correspondente deve ser identificada antes da carga definitiva.

Se não for possível identificar com segurança a instituição de um NIT, o registro deverá permanecer pendente de validação.

### 3.2 Instituição

Representa universidades, institutos, centros de pesquisa e outras ICTs relacionadas ao ecossistema de inovação da Bahia.

Atributos conceituais (contrato backend, tabela `instituicao`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| nome | Nome oficial |
| sigla | Sigla |
| tipo | Universidade, instituto, centro de pesquisa etc. |
| natureza | Pública ou privada |
| site | Site institucional |

Uma instituição pode existir no banco sem que um NIT tenha sido identificado.

Cada instituição poderá estar associada a, no máximo, um NIT no modelo atual.

A presença da instituição em municípios é representada em `instituicao_municipio`, não nesta tabela.

### 3.3 Pesquisador

Representa pesquisadores identificados nas fontes do Observatório/SIMCC.

Atributos conceituais (contrato backend, tabela `pesquisador`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| nome | Nome completo |
| id_simcc | Identificador na fonte |
| id_lattes | Identificador Lattes, quando disponível |
| orcid | Identificador ORCID, quando disponível |

Não armazenar CPF ou outros dados pessoais desnecessários.

### 3.4 Propriedade Intelectual

Representa registros de propriedade intelectual provenientes principalmente da BADEPI.

Atributos conceituais (contrato backend, tabela `propriedade_intelectual`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| identificador_badepi | Identificador original da BADEPI (NOT NULL, UNIQUE) |
| titulo | Título do registro |
| tipo_pi | Modalidade da propriedade intelectual (NOT NULL) |
| numero_processo | Número do processo ou registro |
| data_deposito | Data do depósito |
| data_publicacao | Data de publicação |
| situacao | Situação do registro |
| data_atualizacao_fonte | Data de atualização na fonte |

As modalidades devem respeitar a classificação efetivamente fornecida pela fonte.

Possíveis categorias:

- Patente de invenção;
- Modelo de utilidade;
- Programa de computador;
- Marca;
- Desenho industrial;
- Indicação geográfica;
- Outras modalidades disponibilizadas pela BADEPI.

Não criar campos específicos sem antes inspecionar a estrutura real da fonte.

Não estabelecer `UNIQUE` sobre `numero_processo` isoladamente sem verificar sua semântica na BADEPI.

#### Ausência de id_nit

Não armazenar `id_nit` diretamente nesta tabela. A relação com o NIT é representada em `nit_propriedade_intelectual` (seção 4.4).

### 3.5 Município

Representa os municípios da Bahia.

Atributos conceituais (contrato backend, tabela `municipio`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| codigo_ibge | Código IBGE (CHAR(7), NOT NULL, UNIQUE) |
| nome | Nome do município |
| id_territorio_identidade | Território de Identidade (FK; NULL durante preparação, NOT NULL após validação) |

O código IBGE deve ser utilizado como identificador de integração sempre que disponível.

### 3.6 Território de Identidade

Representa os Territórios de Identidade da Bahia.

Atributos conceituais (contrato backend, tabela `territorio_identidade`):

| Campo | Descrição |
|---|---|
| id | Identificador interno |
| nome | Nome do território |
| codigo | Código de referência, quando disponível (UNIQUE) |

Cada município deve ser relacionado ao seu respectivo Território de Identidade conforme a referência territorial validada.

## 4. Entidades associativas

### 4.1 PESQUISADOR_INSTITUICAO

Resolve o relacionamento N:N entre pesquisadores e instituições.

Atributos (contrato backend, tabela `pesquisador_instituicao`):

| Campo | Descrição |
|---|---|
| id_pesquisador | Pesquisador (PK, FK) |
| id_instituicao | Instituição (PK, FK) |
| tipo_vinculo | Tipo de vínculo |
| data_inicio | Início do vínculo |
| data_fim | Fim do vínculo |

Um pesquisador pode possuir vínculos com diferentes instituições.

Não presumir que todos os vínculos sejam atuais.

Para simplificar o MVP, a chave primária composta permite um único vínculo cadastrado por par pesquisador/instituição. Caso futuramente seja necessário representar diferentes períodos de vínculo, essa tabela poderá evoluir para suportar histórico.

Aplicar `CHECK (data_fim IS NULL OR data_inicio IS NULL OR data_fim >= data_inicio)`.

### 4.2 PI_INSTITUICAO

Resolve o relacionamento N:N entre propriedade intelectual e instituições.

Atributos (contrato backend, tabela `pi_instituicao`):

| Campo | Descrição |
|---|---|
| id_propriedade_intelectual | Propriedade intelectual (PK, FK) |
| id_instituicao | Instituição (PK, FK) |
| papel | Papel da instituição no registro (PK, NOT NULL) |

O papel deve preservar a classificação da fonte, quando disponível.

Exemplos:

- Depositante;
- Titular;
- Cotitular;
- Outro papel identificado.

Não confundir a instituição depositante com a instituição onde o pesquisador trabalha atualmente.

### 4.3 PI_PESQUISADOR

Resolve o relacionamento N:N entre propriedade intelectual e pesquisadores.

Atributos (contrato backend, tabela `pi_pesquisador`):

| Campo | Descrição |
|---|---|
| id | Identificador |
| id_propriedade_intelectual | Propriedade intelectual (FK, NOT NULL) |
| id_pesquisador | Pesquisador (FK, NULL) |
| nome_inventor | Nome do inventor (NOT NULL) |
| papel | Papel do pesquisador no registro |
| ordem | Ordem do participante |

Essa estrutura resolve uma questão importante: o inventor informado na BADEPI nem sempre será identificado no cadastro de pesquisadores.

Nesses casos, o registro continua sendo armazenado com seu nome original em `nome_inventor`, mas sem vínculo com `pesquisador` (`id_pesquisador` nulo).

Assim, não se perdem os inventores que não foram identificados pelo SIMCC.

Exemplos de `papel`: inventor, autor, criador, ou outro papel fornecido pela fonte.

Não duplicar o registro principal de PI para representar múltiplos participantes.

### 4.4 NIT_PI (nit_propriedade_intelectual)

Tabela central da estratégia de validação. Relaciona os NITs às propriedades intelectuais candidatas e registra o estado de validação.

Atributos (contrato backend, tabela `nit_propriedade_intelectual`):

| Campo | Descrição |
|---|---|
| id_nit | NIT (PK, FK) |
| id_propriedade_intelectual | Propriedade intelectual (PK, FK) |
| status_validacao | PENDENTE, CONFIRMADA, NAO_CONFIRMADA ou INCONCLUSIVA (NOT NULL) |
| metodo_identificacao | VINCULO_PESQUISADOR ou NOME_INVENTOR (NOT NULL) |
| metodo_validacao | RELATORIO_NIT ou VALIDACAO_MANUAL (NULL) |
| data_identificacao | Data da identificação (NOT NULL) |
| data_validacao | Data da validação (NULL) |
| referencia_evidencia | Referência da evidência (NULL) |
| observacao | Observação (NULL) |

A chave primária composta (`id_nit`, `id_propriedade_intelectual`) impede que o mesmo NIT tenha duas associações duplicadas com a mesma PI.

A situação de validação é registrada na associação, e não na propriedade intelectual. Dessa forma, a mesma PI pode ter situações diferentes para NITs diferentes.

Toda associação criada automaticamente inicia como `PENDENTE`.

Métodos de identificação previstos (contrato backend):

- `VINCULO_PESQUISADOR`: candidata encontrada pelo vínculo inventor→pesquisador→instituição.
- `NOME_INVENTOR`: candidata encontrada por comparação de nomes.
- `VINCULO_INSTITUICAO`: candidata criada porque a PI está vinculada a uma instituição que possui NIT, independentemente da identificação do inventor.

A transição para `CONFIRMADA` ou `NAO_CONFIRMADA` exige evidência registrada.

### 4.5 INSTITUICAO_MUNICIPIO

Permite registrar a presença de uma instituição em mais de um município sem criar, neste momento, uma tabela completa de campi ou unidades.

Atributos (contrato backend, tabela `instituicao_municipio`):

| Campo | Descrição |
|---|---|
| id_instituicao | Instituição (PK, FK) |
| id_municipio | Município (PK, FK) |
| tipo_localizacao | SEDE, CAMPUS ou UNIDADE (PK, NOT NULL) |

A chave primária composta evita duplicar a mesma localização.

A presença de uma instituição em um município não determina automaticamente a localização de suas PIs nem o vínculo com o NIT.

## 5. Cardinalidades

| Relacionamento | Cardinalidade |
|---|---|
| Instituição — NIT | 1:0..1 |
| Território — Município | 1:N |
| Instituição — Município | N:N |
| Instituição — Pesquisador | N:N |
| Instituição — PI | N:N |
| Pesquisador — PI | N:N |
| NIT — PI | N:N (via `nit_propriedade_intelectual`) |

### 5.1 Regra NIT–Instituição

Esta regra é obrigatória:

- Cada NIT deve estar relacionado a exatamente uma instituição.
- Cada instituição pode estar relacionada a, no máximo, um NIT.
- Uma instituição sem NIT identificado pode permanecer cadastrada.

No banco:

`nit.id_instituicao` deve ser:

- Foreign Key;
- NOT NULL;
- UNIQUE.

Não criar a entidade associativa `nit_instituicao`.

Se a fonte apresentar um relacionamento incompatível, registrar a inconsistência e encaminhar para revisão.

Não descartar nem alterar silenciosamente os registros.

## 6. Modelo territorial

A associação territorial segue a estrutura:

Território de Identidade
    -> Município
        -> Instituição (via instituicao_municipio)

Regras:

- Utilizar código IBGE para municípios.
- Não relacionar município a território apenas por semelhança textual.
- Não presumir que o município institucional seja a residência de um pesquisador.
- A PI poderá envolver instituições de diferentes territórios.

Indicadores territoriais devem explicitar os critérios de atribuição e evitar duplicações indevidas.

## 7. Estratégia de identificação e validação NIT–PI

O vínculo entre uma PI e um NIT é tratado em duas etapas. A associação nunca é presumida pela titularidade da PI.

### 7.1 Etapa 1 — Identificação de PIs candidatas

1. Importar os pesquisadores e seus vínculos institucionais.
2. Importar as propriedades intelectuais da BADEPI.
3. Identificar os inventores de cada PI.
4. Cruzar os inventores com os pesquisadores cadastrados.
5. Identificar as instituições às quais esses pesquisadores estão vinculados e seus respectivos NITs.
6. Criar a associação entre a PI e o NIT em `nit_propriedade_intelectual`, com `status_validacao = PENDENTE`, `metodo_identificacao` correspondente e `data_identificacao` preenchida.

### 7.2 Etapa 2 — Validação das associações

1. Receber um relatório de determinado NIT.
2. Procurar as PIs candidatas correspondentes às comunicações de invenção.
3. Quando houver correspondência comprovada, alterar `status_validacao` para `CONFIRMADA`, preenchendo `metodo_validacao`, `data_validacao` e `referencia_evidencia`.
4. Quando houver evidência de que a PI não passou pelo NIT, marcar `NAO_CONFIRMADA`.
5. Quando as informações não permitirem conclusão, marcar `INCONCLUSIVA`.

### 7.3 Regras da estratégia

- A existência de uma PI vinculada à instituição não comprova o envolvimento do NIT.
- `pi_instituicao` descreve apenas a relação institucional com a PI.
- A criação de candidatos deve seguir exclusivamente as regras de identificação definidas.
- Toda associação criada automaticamente inicia como `PENDENTE`.
- A transição para `CONFIRMADA` ou `NAO_CONFIRMADA` exige evidência registrada.

## 8. Identificação e integração de registros

### 8.1 Instituições

Priorizar:

- Identificadores oficiais;
- CNPJ, quando disponível e aplicável;
- Identificadores institucionais das fontes;
- Siglas;
- Nomes oficiais.

Variações textuais devem ser normalizadas.

Não considerar nomes como identificadores únicos.

### 8.2 Pesquisadores

Priorizar:

- id_simcc;
- id_lattes;
- orcid.

Nomes devem ser utilizados como informação complementar.

### 8.3 Propriedade Intelectual

Priorizar:

- identificador_badepi;
- numero_processo;
- tipo_pi.

A combinação de número de processo e modalidade poderá servir como critério adicional quando a fonte não fornecer identificador único confiável.

### 8.4 Municípios

Priorizar código IBGE.

### 8.5 NITs

Preservar os identificadores da DATANIT ou dos relatórios de origem.

A instituição relacionada deve ser identificada por correspondência validada.

## 9. Tratamento de duplicações

Os processos de ETL devem identificar registros repetidos.

A identificação deve utilizar os identificadores originais e regras específicas para cada entidade.

Não utilizar somente:

- Nome do NIT;
- Nome da instituição;
- Nome do pesquisador;
- Título da PI.

Para registros de PI com vários inventores ou instituições:

- Manter um registro principal na tabela de PI;
- Registrar os relacionamentos em tabelas associativas;
- Não duplicar o ativo de PI para cada participante.

## 10. Procedência dos registros

Todo registro importado deve preservar sua origem.

No ETL, a procedência por lote é registrada em `staging.import_batch` / `staging.raw_records` (schema do ETL), com fonte, identificador original, data de extração e período de referência.

No modelo canônico (backend), a procedência é preservada por campos da própria entidade, conforme a simplificação do MVP:

- `propriedade_intelectual.identificador_badepi`;
- `propriedade_intelectual.data_atualizacao_fonte`;
- `nit_propriedade_intelectual.referencia_evidencia`;
- `nit_propriedade_intelectual.metodo_identificacao` / `metodo_validacao`.

Não existe tabela `lote_importacao` nem `fonte_dados` no MVP. A reintrodução de rastreio por lote no canônico deverá ser avaliada quando o ETL exigir.

## 11. Dicionário de dados e contratos

O ETL deve documentar para cada fonte:

- Campo original;
- Campo de destino;
- Tipo original;
- Tipo de destino;
- Regra de transformação;
- Obrigatoriedade;
- Regra de validação;
- Identificador utilizado.

Não presumir que os campos da fonte correspondam diretamente aos atributos do modelo canônico.

O mapeamento deve ser baseado na inspeção dos arquivos reais.

## 12. Valores ausentes

Diferenciar:

- Zero: ausência confirmada pela fonte;
- Não informado: informação não apresentada;
- Não disponível: informação não obtida;
- Não aplicável: campo que não se aplica ao registro.

Não preencher valores ausentes com valores fictícios.

Não utilizar zero como substituto de `NULL`.

## 13. Limitações conhecidas

As seguintes informações dependem de validação:

- Identificadores disponíveis na DATANIT;
- Identificação institucional dos NITs;
- Correspondência de pesquisadores entre SIMCC e BADEPI;
- Representação de múltiplos titulares;
- Representação de múltiplos inventores;
- Disponibilidade de unidades institucionais (não modeladas no MVP);
- Padronização dos códigos territoriais;
- Campos efetivamente fornecidos pelas fontes.

## 14. Evolução do modelo

O modelo apresentado é a referência conceitual do MVP (versão simplificada, alinhada ao backend).

Mudanças nas cardinalidades ou entidades devem ser documentadas e justificadas.

O modelo lógico e físico devem acompanhar as características reais das fontes e os contratos definidos pelo backend.

Não implementar entidades ou atributos sem necessidade demonstrada.
