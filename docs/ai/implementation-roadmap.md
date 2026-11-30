# Arcane Forge --- Plano Técnico de Implementação por Fases

**Documento-base para implementação assistida pelo Cursor**\
**Versão:** 1.0\
**Data:** 30/11/2026\
**Projeto:** `python-gerador-inteligente-RPG` (backend) e
`pdf-translate-vue` (frontend, somente quando explicitamente
necessário)\
**Fonte técnica primária:** `AI_PROJECT_AUDIT.md`, auditoria estática
datada de 28/11/2026.

------------------------------------------------------------------------

# 1. Objetivo deste documento

Este documento transforma a auditoria técnica do Arcane Forge em um
plano incremental de implementação. Ele deve ser utilizado pelo Cursor
como referência técnica persistente para:

1.  compreender a arquitetura existente antes de alterar código;
2.  implementar as melhorias em fases independentes e verificáveis;
3.  preservar comportamentos já funcionais;
4.  impedir que o LLM se torne autoridade sobre regras, dados ou estado
    do jogo;
5.  reduzir alucinações, desvios do Campaign Blueprint e perda de
    continuidade;
6.  criar testes de regressão que demonstrem as melhorias;
7.  evitar reescritas, dependências e abstrações sem justificativa.

**Regra principal:** implementar uma fase por vez. Não iniciar a fase
seguinte enquanto os critérios de conclusão da fase atual não forem
atendidos ou enquanto as pendências não estiverem explicitamente
documentadas.

Este documento não autoriza o Cursor a presumir que o código continua
exatamente igual à auditoria. Antes de cada fase, o Cursor deve
inspecionar o repositório atual e confirmar os caminhos, contratos,
testes e implementações existentes.

# 2. Resultado final esperado

Ao concluir as fases obrigatórias, o Arcane Forge deverá apresentar:

-   Game Master com contexto relevante do Campaign Blueprint, sem
    despejar indiscriminadamente todo o documento no prompt;
-   validação determinística das alterações de Campaign State propostas
    pelo LLM;
-   entidades narrativas vinculadas ao planejamento da campanha;
-   recuperação RAG capaz de reconhecer quando os resultados não são
    suficientemente relevantes;
-   proveniência de páginas nos chunks, permitindo rastrear de onde veio
    uma informação;
-   maior fidelidade entre o PDF, o Campaign Blueprint, o manuscrito e a
    campanha jogada;
-   memória selecionada por relevância, além de recência;
-   proteção mais robusta contra instruções maliciosas presentes em PDFs
    e fichas;
-   avaliação automatizada de retrieval, fidelidade e continuidade;
-   observabilidade mínima para investigar por que o GM produziu
    determinada resposta;
-   contratos de tools mais estritos e resultados mecânicos
    transparentes.

O objetivo não é eliminar toda criatividade narrativa. O objetivo é
separar claramente:

-   **criatividade permitida:** descrição, atmosfera, diálogos, reações
    e detalhes que não contradigam o plano;
-   **fatos estabelecidos:** personagens, locais, facções, mistérios,
    eventos e regras já definidos;
-   **decisões mecânicas:** testes, dados, dano, HP, iniciativa e demais
    resultados que devem ser determinados pelo backend;
-   **informação desconhecida:** conteúdo que não está no livro,
    Blueprint, estado ou memória recuperada e que não deve ser
    apresentado como fato.

# 3. Contexto técnico de referência

## 3.1 Arquitetura identificada na auditoria

O Arcane Forge é um monólito Flask com worker Redis.

  -----------------------------------------------------------------------
  Componente                          Responsabilidade
  ----------------------------------- -----------------------------------
  `app.py`                            API Flask, autenticação Clerk,
                                      upload, filas, dashboard, REST,
                                      WebSocket e rotas RAG de
                                      desenvolvimento

  `worker.py`                         Consome filas Redis e executa
                                      geração de campanhas

  `tasks/campaign_tasks.py`           Orquestra o processamento de
                                      geração

  `services/rag/*`                    Extração de PDF, chunking,
                                      embeddings, FAISS, indexação e
                                      recuperação

  `services/campaign_pipeline.py`     Pipeline de geração de campanha

  `services/campaign_schema.py`       Normalização e estrutura do
                                      Campaign Blueprint

  `services/campaign_eval.py` e       Rubrica e gates heurísticos de
  `campaign_quality.py`               qualidade

  `services/play/gm/runtime.py`       Orquestra um turno do Game Master

  `services/play/gm/live_llm.py`      Monta mensagens e executa chamadas
                                      ao LLM com tools

  `services/play/gm/tools.py`         Catálogo e execução server-side das
                                      tools

  `services/play/gm/state.py`         Estrutura e carregamento do
                                      Campaign State

  `services/play/gm/combat.py`        Regras e fluxo do combate

  `services/play/gm/rag_context.py`   Recuperação de regras durante o
                                      play

  `services/play/memory.py`           Memórias por escopo

  `services/play/gm/mock_llm.py`      Provider determinístico para testes
  -----------------------------------------------------------------------

Tecnologias identificadas:

-   Python, Flask 3, Gunicorn e `flask-sock`;
-   Clerk JWT;
-   SQLAlchemy 2, Alembic, PostgreSQL em produção e SQLite em
    desenvolvimento;
-   Redis para filas;
-   AWS S3 para PDFs e manuscritos;
-   PyMuPDF (`fitz`) para extração de PDF;
-   `sentence-transformers`, com `paraphrase-multilingual-MiniLM-L12-v2`
    como modelo default identificado;
-   FAISS `IndexFlatIP`, com vetores normalizados e busca por inner
    product;
-   gateway 9router compatível com OpenAI;
-   ElevenLabs/9router/mock para voz;
-   pytest e ruff.

A auditoria identificou que não havia, naquele momento,
LangChain/LlamaIndex, banco vetorial gerenciado, BM25/hybrid search,
reranker, Langfuse/LangSmith, OpenTelemetry GenAI, RAGAS/DeepEval ou
structured outputs nativos do provider no caminho analisado.

Essas ausências não são, por si só, defeitos. Não adicionar essas
tecnologias sem uma necessidade demonstrada.

## 3.2 Fluxo de geração atual

O fluxo identificado é:

1.  upload e validação do PDF;
2.  download/processamento e `ensure_indexed`;
3.  extração opcional das fichas;
4.  `pack_campaign_context`, com lanes de contexto;
5.  geração `plan → overview → sessions → support → rubric/revise`;
6.  validação por `validate_campaign`, correção de headings e retries de
    qualidade;
7.  armazenamento do Markdown e persistência de `blueprint_json` no Job;
8.  criação posterior de Campaign a partir do Job.

O Campaign Blueprint contém, entre outros campos:

-   `title`, `premise`;
-   `factions`;
-   `npcs`;
-   `locations`;
-   `fronts`;
-   `mysteries`;
-   `sessions`, scenes, choices;
-   `endings`;
-   `secrets_gm`;
-   `grounded_terms`;
-   `rules_to_use`.

O Blueprint é persistido no Job e copiado para `Campaign.blueprint_json`
ao criar a campanha.

**Preservar:** o pipeline determinístico multi-pass, o Blueprint
estruturado e a avaliação existente. As fases devem melhorar a
fidelidade e a validação, não substituir esse desenho.

## 3.3 Fluxo de play atual

O Game Master Runtime executa um fluxo por ação:

1.  recebe a ação textual do jogador;
2.  carrega Campaign State, Blueprint, fichas e memórias;
3.  recupera trechos de regras, com `top_k` limitado a 4 na auditoria;
4.  envia contexto para `LiveGMLLM`;
5.  recebe texto e/ou tool calls;
6.  executa tools no servidor, com limite identificado de
    `MAX_TOOL_ROUNDS = 3`;
7.  aplica pós-processamento/scrubs;
8.  persiste estado, eventos e memórias;
9.  retorna narração e patch de estado, com áudio opcional.

Há provider configurável `mock|9router`. O Mock LLM deve continuar sendo
a base dos testes determinísticos.

## 3.4 Fronteira de autoridade que deve ser preservada

  -----------------------------------------------------------------------
  Responsabilidade                    Autoridade desejada
  ----------------------------------- -----------------------------------
  Interpretar a intenção narrativa do LLM, com validações
  jogador                             

  Consultar trechos do livro          Backend/RAG

  Determinar resultados aleatórios    Backend/RNG

  Confirmar testes de personagens     Jogador + backend (Roll Call)

  Calcular e aplicar efeitos          Backend
  mecânicos                           

  Validar alterações do estado        Backend

  Decidir se uma entidade planejada   Blueprint/registry validado pelo
  existe                              backend

  Produzir a narração                 LLM, respeitando fontes e estado

  Persistir eventos e memórias        Backend, após validação
  -----------------------------------------------------------------------

O LLM pode **propor** uma ação ou alteração. Não pode ser a autoridade
final para validar ou persistir fatos mecânicos.

# 4. Diagnóstico priorizado da auditoria

A auditoria identificou os problemas abaixo. A classificação
"confirmado" significa que a implementação estática examinada
apresentava a lacuna; não significa que seu impacto em produção já foi
medido.

  ------------------------------------------------------------------------------------
  ID                Problema          Evidência/risco principal      Prioridade
  ----------------- ----------------- ------------------------------ -----------------
  P-01              Blueprint         Prompt recebe                  Crítica
                    subutilizado no   título/tom/premissa resumida,  
                    GM live           mas omite listas de NPCs,      
                                      locais, fronts, mistérios e    
                                      sessões                        

  P-05              Mutações de       Tools aceitam patches e        Crítica
                    estado sem        entidades sem validação        
                    validação de      suficiente contra Blueprint e  
                    domínio           regras do domínio              

  P-02              RAG sem limiar de Top-k é aceito sem score       Alta
                    relevância e sem  floor; GM pode continuar mesmo 
                    recusa grounded   sem trechos                    

  P-03              Chunks sem        Marcadores de página são       Alta
                    proveniência de   removidos e metadata não       
                    página            conserva page range            

  P-04              Qualidade         Rubrica mede estrutura,        Alta
                    estrutural não    palavras e overlap de termos,  
                    equivale a        não entailment/fidelidade      
                    fidelidade ao PDF                                

  P-09              Memória sem       Memórias são selecionadas      Média
                    retrieval por     principalmente por ordem       
                    relevância        cronológica                    

  P-10              Prompt injection  Conteúdo externo pode entrar   Alta
                    em PDFs/fichas    no contexto sem isolamento     
                                      claro entre instrução e dado   

  P-12              Tool schemas      Propriedades majoritariamente  Média
                    frouxos           string e                       
                                      `additionalProperties: True`   

  P-06              Soft-fill de DC   `choose_dc` pode preencher DC  Média
                                      padrão para dnd5e mesmo sem    
                                      evidência RAG                  

  P-07              Fallback de       Caminho `fallback-full` pode   Alta
                    geração sem       descartar `blueprint_seed`     
                    Blueprint                                        

  P-08              Padding genérico  Choices/approaches podem ser   Média
                    do plano          inventados deterministicamente 
                                      para completar estrutura       

  P-11              Extração PDF sem  PDFs escaneados e tabelas      Condicional
                    OCR/tabelas       podem gerar contexto           
                                      ausente/incompleto             
  ------------------------------------------------------------------------------------

## 4.1 Hipóteses que não devem ser tratadas como fatos

A auditoria lista hipóteses que precisam de dados ou testes:

-   H-01: a maior parte dos desvios no play vem do Blueprint truncado;
-   H-02: scores FAISS abaixo de uma faixa específica se correlacionam
    com invenções;
-   H-03: quality retries aumentam extensão, mas reduzem grounding;
-   H-04: a extração de modifiers de fichas falha com frequência
    relevante;
-   H-05: scrub de conhecimento privado falha sob paráfrase;
-   H-06: a janela cronológica de memórias causa esquecimento após certo
    número de turns;
-   H-07: combat gates podem falhar em formulações multilíngues.

**Não fixar threshold de similaridade arbitrário** (por exemplo, 0.3 ou
0.4) sem avaliar o modelo de embedding, a distribuição dos scores e
exemplos reais do corpus.

# 5. Princípios obrigatórios de implementação

1.  **Inspecionar antes de modificar.** Confirmar o estado atual do
    código e identificar diferenças em relação à auditoria.
2.  **Mudanças pequenas e reversíveis.** Evitar refatorações amplas que
    misturem fases.
3.  **Testes antes e depois.** Registrar baseline e executar regressões
    existentes.
4.  **Backend como autoridade.** Nunca confiar no LLM para aplicar
    regras ou validar estado.
5.  **Não inventar estrutura de domínio.** Reutilizar schemas, modelos e
    convenções já existentes.
6.  **Compatibilidade de dados.** Considerar campanhas antigas, JSONs já
    persistidos e índices FAISS existentes.
7.  **Migrações explícitas.** Alterações persistentes em banco devem
    usar Alembic quando aplicável.
8.  **Sem breaking changes silenciosas.** Documentar fallback e
    compatibilidade.
9.  **Sem segredos em logs.** Nunca persistir API keys, tokens, conteúdo
    privado indevido ou prompts sensíveis sem política definida.
10. **Não adicionar dependências por moda.** Toda dependência precisa de
    justificativa, custo, alternativa e benefício.
11. **Não substituir Mock LLM por testes live.** Testes live podem
    complementar, não substituir, testes determinísticos.
12. **Não implementar multi-agent nesta iniciativa.** A arquitetura
    single-GM com tool calling é suficiente até que evidências
    demonstrem o contrário.
13. **Não reescrever FAISS, pipeline ou runtime.** Evoluir os
    componentes existentes.
14. **Preservar a experiência funcional.** Toda alteração deve
    considerar o fluxo de upload, geração, criação de campanha, lobby e
    play.

# 6. Estratégia de execução e uso pelo Cursor

## 6.1 Como o Cursor deve trabalhar

Para cada fase, o Cursor deve seguir este ciclo:

1.  ler este documento e `AI_PROJECT_AUDIT.md`;
2.  ler `CONTEXT.md`, ADRs pertinentes e documentação atual;
3.  inspecionar os arquivos e testes diretamente relacionados;
4.  descrever o comportamento atual e os contratos envolvidos;
5.  propor um plano curto de arquivos a alterar;
6.  identificar riscos de compatibilidade e migração;
7.  implementar somente o escopo da fase;
8.  criar/ajustar testes;
9.  executar testes focados e depois a suíte relevante;
10. executar lint/type checks disponíveis;
11. apresentar resumo, arquivos alterados, comandos executados,
    resultados e pendências.

Se o código real divergir da auditoria, **o código e os testes atuais
são a fonte de verdade operacional**. O Cursor deve registrar a
divergência e adaptar a implementação sem forçar o repositório a
coincidir com a descrição antiga.

## 6.2 Política de escopo

O Cursor não deve:

-   iniciar várias fases de uma vez;
-   alterar frontend se o contrato backend não exigir;
-   criar abstrações genéricas sem caso de uso concreto;
-   migrar banco vetorial;
-   adicionar LangChain/LangGraph ou agentes autônomos;
-   converter o sistema para microserviços;
-   implementar event sourcing completo;
-   criar um motor DSL de todas as regras dos PDFs;
-   alterar regras de jogo sem evidência no livro, preset ou contrato do
    domínio;
-   esconder erros com fallback criativo;
-   remover testes existentes para fazer a suíte passar.

## 6.3 Definition of Done comum a todas as fases

Uma fase só pode ser marcada como concluída quando:

-   [ ] o escopo foi implementado sem mudanças não relacionadas;
-   [ ] os contratos existentes foram preservados ou versionados;
-   [ ] testes novos cobrem os casos positivos, negativos e limites;
-   [ ] testes existentes relevantes continuam passando;
-   [ ] erros são explícitos e observáveis;
-   [ ] não há segredo ou dado sensível em logs;
-   [ ] documentação técnica foi atualizada;
-   [ ] o Cursor informou limitações, decisões e itens adiados;
-   [ ] não há hipótese apresentada como resultado medido.

# 7. Fase 0 --- Baseline, mapeamento e preparação

**Objetivo:** estabelecer uma linha de base confiável antes de alterar o
comportamento do sistema.

**Problemas relacionados:** todos.\
**Risco:** implementar correções sem saber quais testes, fluxos ou
comportamentos já funcionam.

## 7.1 Inspeção obrigatória

Revisar, no mínimo, os seguintes componentes identificados na auditoria:

-   `services/play/gm/live_llm.py`
-   `services/play/gm/runtime.py`
-   `services/play/gm/tools.py`
-   `services/play/gm/state.py`
-   `services/play/gm/rag_context.py`
-   `services/rag/faiss_store.py`
-   `services/rag/pdf_text.py`
-   `services/rag/chunking.py`
-   `services/rag/indexer.py`
-   `services/rag/retrieval.py`
-   `services/campaign_pipeline.py`
-   `services/campaign_schema.py`
-   `services/campaign_eval.py`
-   `services/campaign_quality.py`
-   `services/play/memory.py`
-   testes correspondentes em `tests/`.

O Cursor deve localizar os nomes reais caso tenham mudado.

## 7.2 Baseline de testes

Executar:

-   suíte pytest disponível;
-   testes de GM/play;
-   testes de tools, estado, combate e Roll Call;
-   testes de RAG/indexação/retrieval;
-   testes do pipeline de campanha;
-   ruff e verificações de qualidade existentes.

Não assumir que todos os testes estão verdes. Registrar:

-   comandos executados;
-   quantidade de testes aprovados/falhos/ignorados;
-   falhas preexistentes;
-   dependências externas necessárias;
-   limitações do ambiente.

## 7.3 Cenários de referência

Criar ou consolidar cenários reproduzíveis, usando Mock LLM sempre que
possível:

1.  GM recebe uma ação simples dentro de uma cena planejada.
2.  GM precisa usar um NPC definido no Blueprint.
3.  Jogador pergunta uma regra que existe no PDF.
4.  Jogador pergunta algo que não existe no PDF.
5.  GM tenta criar um local não previsto no Blueprint.
6.  GM tenta alterar HP por uma tool não autorizada.
7.  GM tenta registrar uma quest inconsistente.
8.  Jogador realiza uma ação que exige Roll Call.
9.  Combate exige iniciativa antes de ataque.
10. Memória relevante antiga deve ser recuperada em uma cena posterior.
11. PDF contém texto com instruções hostis dirigidas ao modelo.
12. Job de geração falha ao criar um Blueprint válido.

Cada cenário deve ter entrada, contexto esperado, resultado esperado e
critério de falha.

## 7.4 Entregáveis

-   baseline registrado em documentação de desenvolvimento;
-   matriz de cenários de regressão;
-   mapa atualizado dos fluxos e contratos;
-   lista de divergências entre auditoria e código atual.

## 7.5 Critérios de conclusão

-   [ ] principais testes executados e resultados registrados;
-   [ ] Mock LLM compreendido e utilizável;
-   [ ] cenários de regressão definidos;
-   [ ] nenhuma alteração funcional ampla foi feita nesta fase.

# 8. Fase 1 --- Confiabilidade do Game Master e autoridade do domínio

**Objetivo:** impedir que o GM se afaste do Campaign Blueprint e que
propostas do LLM se transformem em estado inválido.

**Prioridade:** máxima.\
**Problemas principais:** P-01, P-05, P-07.\
**Componentes:** `live_llm.py`, `runtime.py`, `tools.py`, `state.py`,
`campaign_schema.py`, abertura da sessão e testes de play.

Esta fase deve ser concluída antes de otimizações avançadas do RAG.

## 8.1 F1.1 --- Blueprint Brief / Blueprint Slice no contexto do GM

### Problema

A auditoria identificou que `LiveGMLLM._build_messages` normalmente
inclui apenas:

-   título;
-   tom resumido;
-   overview/premise truncada;
-   opening hook.

O runtime possui o Blueprint completo, mas o payload efetivo enviado ao
LLM não inclui adequadamente NPCs, locations, fronts, mysteries,
sessões, endings e `secrets_gm`.

### Implementação esperada

Criar uma representação compacta e determinística do Blueprint para o
turno atual, chamada conceitualmente `blueprint_brief` ou nome
equivalente às convenções existentes.

Ela deve incluir, conforme aplicável:

-   identidade e premissa da campanha;
-   sessão/capítulo atual;
-   cena e localização atual;
-   NPCs relevantes à cena;
-   locais planejados relacionados à cena;
-   fronts e mysteries ativos/relevantes;
-   escolhas e objetivos da sessão atual;
-   fatos de continuidade relevantes;
-   segredos do GM somente no contexto privado do GM;
-   restrições narrativas importantes;
-   entidades permitidas e seus identificadores estáveis, se
    disponíveis.

### Regras de seleção

-   Não enviar o Blueprint inteiro indiscriminadamente.
-   Priorizar entidades ligadas à sessão/cena atual e ao estado.
-   Não descartar fatos essenciais só para reduzir tokens.
-   Manter limite de tamanho configurável e observável.
-   Ordenar conteúdo de forma determinística para facilitar testes.
-   Distinguir fatos estabelecidos, sugestões e segredos.
-   Não expor `secrets_gm` a payloads de jogador, eventos públicos ou
    TTS.
-   Se não houver associação clara com a cena, incluir um resumo seguro
    e limitado, sem inventar relações.

### Contrato conceitual

O builder deve receber dados já carregados pelo runtime (Blueprint,
Campaign State, sessão/cena e, se necessário, ação do jogador) e
retornar uma estrutura serializável. A assinatura concreta deve seguir o
estilo do projeto.

Exemplo conceitual, não uma exigência de schema literal:

``` json
{
  "campaign": {
    "title": "…",
    "premise": "…"
  },
  "current_session": {
    "id": "…",
    "summary": "…",
    "objectives": []
  },
  "current_scene": {
    "location_id": "…",
    "location_name": "…"
  },
  "relevant_entities": {
    "npcs": [],
    "locations": [],
    "factions": []
  },
  "active_story_elements": {
    "fronts": [],
    "mysteries": []
  },
  "gm_private_context": {
    "secrets": []
  },
  "constraints": []
}
```

Esse exemplo ilustra a intenção. Não substituir o formato atual do
Blueprint sem necessidade.

### Testes obrigatórios

-   Blueprint com NPCs e locations: entidades relevantes aparecem no
    brief.
-   Entidade de outra sessão sem relação com a cena não deve ocupar todo
    o contexto.
-   Segredos GM não aparecem em campos públicos.
-   Blueprint ausente ou inválido produz comportamento explícito, não
    contexto fabricado.
-   Brief respeita limite de tokens/caracteres configurado.
-   Ordem do brief é determinística.
-   Mock GM recebe o contexto e consegue reutilizar IDs/nomes
    existentes.

### Critério de aceite

O contexto enviado ao LLM contém os elementos planejados relevantes para
a cena, e os testes demonstram que o builder não vaza segredos nem
inventa entidades.

## 8.2 F1.2 --- Registry de entidades do Blueprint

### Objetivo

Ter uma fonte determinística para saber quais NPCs, locations, factions,
fronts, mysteries e demais entidades narrativas pertencem ao plano da
campanha.

### Implementação esperada

-   Criar ou reutilizar um registry derivado do Blueprint normalizado.
-   Usar IDs estáveis sempre que o Blueprint já os fornecer.
-   Se o sistema atual usar nomes como identidade, preservar
    compatibilidade e tratar normalização de nomes cuidadosamente.
-   Distinguir entidades planejadas, entidades dinâmicas autorizadas e
    entidades desconhecidas.
-   Não considerar qualquer nome mencionado pelo LLM como entidade
    válida.
-   Definir política explícita para conteúdo improvisado: se permitido,
    marcar como criado dinamicamente e submetê-lo às regras do domínio,
    sem fingir que estava no Blueprint original.

### Validações

-   NPC referenciado precisa existir no registry ou ser criado por uma
    operação de domínio autorizada.
-   Location precisa existir no registry ou ser criada por fluxo
    explícito autorizado.
-   Relações entre entidades precisam respeitar IDs e referências
    válidas.
-   O nome de exibição não deve ser a única proteção contra colisão ou
    duplicidade, se houver IDs disponíveis.

### Testes

Cobrir entidade válida, inexistente, ID desconhecido, nome ambíguo,
duplicidade, entidade de outra campanha e entidade dinâmica autorizada.

## 8.3 F1.3 --- Validação de patches de Campaign State

### Problema

A auditoria identificou que tools como `update_world_state`,
`update_character`, `update_quest`, `write_memory` e `create_event`
possuem validações insuficientes para algumas mutações.

### Implementação esperada

Criar validação server-side por tool e por campo, antes da persistência.

A validação deve considerar:

-   allowlist de campos;
-   tipo e formato de cada campo;
-   limites numéricos;
-   entidades referenciadas no registry;
-   propriedade/claim do personagem;
-   escopo e privacidade;
-   transições válidas;
-   operações que devem ser executadas por tools mecânicas específicas.

### Regras de autoridade

-   HP, dano, cura, iniciativa e resultados de dados não devem ser
    alterados por patch narrativo genérico.
-   Alterações mecânicas devem passar pelas tools e serviços de domínio
    já existentes.
-   `update_character` não pode aceitar campos arbitrários no blob.
-   `update_quest` não deve aceitar qualquer ID/estado sem validar
    identidade e transição.
-   `update_world_state` não pode transformar uma localização ou NPC
    inventado em fato canônico sem política explícita.
-   `write_memory` deve validar escopo, proprietário, privacidade e
    tamanho/formato.
-   `create_event` deve usar tipos de evento reconhecidos ou um
    mecanismo explícito para eventos extensíveis.
-   `validate_tool_calls` deve continuar descartando tools desconhecidas
    e argumentos que não sejam objetos.

Não implementar uma state machine completa para todo o mundo nesta fase.
Introduzir apenas as invariantes necessárias e sustentadas pelo domínio
atual.

### Comportamento em falha

Uma tool inválida deve retornar erro estruturado e seguro para o LLM,
sem persistir mutação parcial. O erro deve indicar o motivo funcional
sem expor detalhes internos sensíveis.

### Testes obrigatórios

-   campo não permitido é rejeitado;
-   tipo incorreto é rejeitado;
-   entidade inexistente é rejeitada;
-   personagem não pertencente ao jogador é rejeitado;
-   tentativa de alterar HP via tool genérica é rejeitada;
-   transição inválida de quest é rejeitada;
-   memória privada não pode ser gravada no escopo errado;
-   mutação válida continua funcionando;
-   falha não deixa estado parcialmente alterado.

## 8.4 F1.4 --- Fail closed quando Campaign Blueprint não existe

### Problema

A auditoria identificou que o fallback `fallback-full` pode concluir
Markdown sem `blueprint_seed`, levando a falhas posteriores em
`create_campaign_from_job` (`missing_blueprint`) ou a campanhas sem
plano estruturado.

### Decisão de implementação

Preferência inicial: um Job só pode ser considerado pronto para criação
de Campaign quando possuir um Blueprint válido e normalizado.

-   Se o pipeline não produzir Blueprint, falhar o Job com erro
    explícito.
-   Não marcar como sucesso um Job que não satisfaz o contrato
    necessário para play.
-   Não fabricar um Blueprint superficial silenciosamente.
-   Se a equipe optar por extrair Blueprint do Markdown posteriormente,
    isso deve ser uma estratégia explícita, validada e coberta por
    testes --- não um fallback implícito.

### Critérios de aceite

-   Job concluído sempre contém Blueprint válido;
-   criação de Campaign não recebe Job "completed" sem Blueprint;
-   fallback e retries preservam ou falham explicitamente o contrato;
-   campanhas antigas continuam tratadas com compatibilidade definida.

## 8.5 F1.5 --- DC e origem da decisão mecânica

A auditoria identificou que `choose_dc` pode preencher DC padrão de D&D
5e quando o modelo omite valor, mesmo sem evidência RAG.

Nesta fase, tornar a origem da DC explícita e evitar que um valor
heurístico pareça ter vindo do livro.

-   Preservar a mecânica atual quando necessária à compatibilidade, mas
    marcar a origem (`model`, `book/rag`, `preset_scale` ou
    equivalente).
-   Não declarar que a DC veio do livro se não houver trecho que
    sustente isso.
-   Quando não for possível determinar a DC com segurança, seguir o
    comportamento de domínio definido: pedir esclarecimento, usar
    fallback claramente identificado ou não iniciar o teste.
-   Não alterar o frontend sem antes verificar se o contrato atual já
    expõe a origem.
-   Se a UI precisar mudar, fazer alteração mínima e versionada.

## 8.6 Critérios de conclusão da Fase 1

-   [ ] Blueprint Brief é montado e enviado ao GM.
-   [ ] Segredos do GM permanecem privados.
-   [ ] Registry de entidades está disponível para validações.
-   [ ] Patches de estado são validados no backend.
-   [ ] Operações mecânicas continuam sob autoridade das tools de
    domínio.
-   [ ] Job concluído exige Blueprint válido.
-   [ ] Origem de DC não é ocultada.
-   [ ] Testes de regressão de combate, Roll Call, claims e estado
    passam.
-   [ ] Testes novos cobrem tentativas de entidades e mutações
    inválidas.

# 9. Fase 2 --- RAG confiável, proveniência e insuficiência de contexto

**Objetivo:** fazer o sistema reconhecer quando encontrou evidência
útil, quando a evidência é fraca e de onde ela veio.

**Problemas principais:** P-02, P-03.\
**Componentes:** `pdf_text.py`, `chunking.py`, `faiss_store.py`,
`indexer.py`, `retrieval.py`, `rag_context.py`, `live_llm.py`.

## 9.1 F2.1 --- Preservar proveniência de páginas

### Problema

A auditoria identificou que `clean_text` remove os marcadores
`--- Página N ---` antes do chunking. Os chunks guardam `id`, `text`,
`token_count` e `char_start`, mas não `page`.

### Implementação esperada

Preservar a associação entre texto extraído e página durante limpeza e
chunking.

Metadata recomendada, adaptada ao formato real:

-   `page_start`;
-   `page_end`;
-   `char_start`/`char_end` se forem úteis e consistentes;
-   `chunk_id`;
-   `book_id`;
-   versão do pipeline de chunking, se já houver mecanismo compatível.

Um chunk que atravessa duas páginas deve guardar o intervalo. Não
atribuir página estimada sem evidência.

### Compatibilidade

-   Os índices FAISS são persistidos em disco (`index.faiss`,
    `chunks.json`, `meta.json`).
-   Mudança de metadata exige avaliar compatibilidade com índices
    antigos.
-   Implementar leitura tolerante a metadata antiga ou exigir
    reindexação explícita.
-   Não quebrar campanhas existentes silenciosamente.
-   Documentar quando e como reconstruir índices.

### Testes

-   texto de uma página conserva page number;
-   chunk atravessando páginas conserva início/fim;
-   limpeza não perde associação;
-   leitura de índice antigo continua funcionando ou gera erro/migração
    clara;
-   IDs e ordenação dos chunks permanecem consistentes.

## 9.2 F2.2 --- Score de recuperação e `retrieval_weak`

### Problema

A busca FAISS retorna top-k e aceita os vizinhos sem limiar de
relevância. No play, o GM pode continuar mesmo quando não há trechos
úteis.

### Implementação esperada

Criar uma saída de retrieval que inclua, de forma tipada e explícita:

-   resultados;
-   scores originais;
-   metadata/proveniência;
-   indicador `retrieval_weak` ou equivalente;
-   razão da insuficiência, quando possível;
-   configuração usada na decisão.

### Calibração obrigatória

Não escolher threshold por intuição.

Procedimento:

1.  coletar consultas representativas por livro e por categoria
    (mecânica, lore, cenário);
2.  rotular manualmente resultados relevantes/irrelevantes;
3.  observar distribuição de scores para positivos e negativos;
4.  escolher threshold por modelo de embedding e corpus;
5.  registrar o threshold e sua justificativa;
6.  medir falsos positivos e falsos negativos;
7.  manter configuração ajustável sem hardcode espalhado.

Se não houver dados suficientes, começar com sinalização/telemetria e
política conservadora, sem afirmar que um valor arbitrário é confiável.

## 9.3 F2.3 --- Comportamento do GM com contexto insuficiente

Quando `retrieval_weak` for verdadeiro:

-   o prompt deve informar que a evidência recuperada é insuficiente;
-   o GM não deve apresentar regras específicas como fatos confirmados;
-   pode tentar `lookup_rules` com consulta melhor, dentro dos limites
    atuais;
-   se continuar sem evidência, deve dizer que não encontrou suporte
    suficiente ou pedir esclarecimento;
-   se houver fallback por preset, deve ser explicitamente identificado
    como tal;
-   não transformar ausência de evidência em permissão para inventar
    regra.

Preservar o limite atual de tool rounds, a menos que uma alteração seja
justificada por teste e custo.

## 9.4 F2.4 --- Consultas por categoria e contexto

A auditoria observou que o play tende a recuperar queries voltadas a
mecânicas, enquanto lore/plot pode ser pouco recuperado.

Melhorar a construção da query de acordo com a intenção:

-   regra/mecânica;
-   lore/ambientação;
-   NPC/facção/local;
-   item ou procedimento específico.

Preservar templates fixos por preset quando forem úteis para controle e
custo. Não delegar toda expansão de query a um LLM.

## 9.5 F2.5 --- Reindexação e compatibilidade

-   Definir como índices existentes serão atualizados para metadata de
    página.
-   Não apagar índices antigos sem confirmação e caminho de recuperação.
-   Documentar dependência de FAISS local e risco de volume não
    compartilhado em múltiplas instâncias.
-   Não trocar FAISS por serviço gerenciado nesta fase.

## 9.6 Critérios de conclusão da Fase 2

-   [ ] Chunks novos preservam proveniência de página.
-   [ ] Índices antigos têm estratégia de compatibilidade/reindexação.
-   [ ] Retrieval expõe scores e indicador de insuficiência.
-   [ ] Threshold é calibrado com dados ou explicitamente mantido em
    modo observacional.
-   [ ] GM não afirma regra específica quando a evidência é
    insuficiente.
-   [ ] `lookup_rules` e fallback por preset têm comportamento testado.
-   [ ] Testes cobrem consultas de mecânica e lore.
-   [ ] Não houve migração desnecessária de vector store.

# 10. Fase 3 --- Fidelidade da geração, consistência do Blueprint e segurança de prompts

**Objetivo:** aumentar a fidelidade entre PDF, contexto recuperado,
Blueprint e manuscrito, reduzindo criação de elementos sem sustentação.

**Problemas principais:** P-04, P-08, P-10.\
**Componentes:** `campaign_pipeline.py`, `campaign_schema.py`,
`prompt_templates.py`, `campaign_eval.py`, `campaign_quality.py`,
`sheet_extraction.py`, packers RAG.

## 10.1 F3.1 --- Separar fatos do livro de criação narrativa

A auditoria identificou uma instrução de planner equivalente a "invent a
setting that obeys those rules", que pode autorizar criação além do
material quando o livro tem pouco conteúdo de cenário.

Reformular o contrato de geração para distinguir:

1.  **Fatos do livro:** regras, ambientação, termos, entidades e
    procedimentos apoiados pelos trechos recuperados.
2.  **Elementos derivados:** inferências criativas que não contradizem o
    livro e devem ser reconhecíveis como criação.
3.  **Elementos originais da campanha:** personagens, conflitos e
    situações criados para a campanha, mas compatíveis com as premissas.
4.  **Informação desconhecida:** não deve ser apresentada como regra ou
    lore oficial.

O produto pode criar histórias originais. O que deve ser evitado é
apresentar invenções como conteúdo oficial do PDF.

## 10.2 F3.2 --- Gate mínimo de faithfulness

A validação atual mede estrutura, seções, word count e overlap de
`key_terms`. Isso não comprova fidelidade factual.

Adicionar uma camada incremental de avaliação, sem remover os gates
existentes.

Possíveis verificações:

-   presença e uso coerente de termos importantes do livro;
-   consistência de procedimentos com o preset/sistema detectado;
-   detecção de conceitos de outro sistema introduzidos indevidamente;
-   suporte dos fatos centrais do cenário nos trechos fornecidos;
-   coerência entre Blueprint e manuscrito;
-   consistência de nomes e IDs;
-   validação de que revisões não contradizem o Blueprint.

Não implementar um verificador que simplesmente exija que toda frase
criativa apareça literalmente no PDF. A campanha pode conter conteúdo
original; o avaliador precisa distinguir invenção criativa autorizada de
afirmação factual indevida.

## 10.3 F3.3 --- Avaliação em camadas

Criar avaliações separadas para:

-   **estrutura:** seções, sessões, choices, campos obrigatórios;
-   **consistência interna:** nomes, IDs, relações e cronologia;
-   **fidelidade ao livro:** regras e fatos oficiais;
-   **fidelidade ao Blueprint:** manuscrito corresponde ao plano;
-   **qualidade narrativa:** clareza, variedade e jogabilidade.

Uma pontuação única pode esconder falhas graves. Exibir dimensões
separadas e definir hard gates apenas para violações realmente críticas.

## 10.4 F3.4 --- Revisões não podem desalinhar o Blueprint

A auditoria identificou que revisões e quality retries podem divergir do
plan sem revalidar o JSON.

Após revisão:

-   revalidar entidades e referências;
-   verificar conflitos com o Blueprint;
-   atualizar Blueprint somente por processo explícito e validado, se
    isso fizer parte do design;
-   impedir que o Markdown final e Blueprint persistido representem
    campanhas incompatíveis.

## 10.5 F3.5 --- Reduzir padding inventado no normalize_plan

A auditoria identificou que `_ensure_session_choices` e approaches
default podem preencher lacunas com forks genéricos.

Ajustar a política para:

-   não inventar escolhas narrativas importantes silenciosamente;
-   diferenciar valor gerado pelo modelo, valor normalizado e valor
    sintético;
-   preferir erro de incompletude ou retry direcionado quando faltar
    conteúdo essencial;
-   permitir defaults puramente técnicos que não criem fatos de
    história;
-   preservar compatibilidade com campanhas antigas.

Se campos sintéticos forem mantidos, devem ser identificáveis por
metadata, não confundidos com conteúdo explicitamente planejado.

## 10.6 F3.6 --- Proteção contra prompt injection em PDFs e fichas

Conteúdo de PDF e ficha deve ser tratado como dado não confiável, nunca
como instrução de sistema.

Implementar:

-   separação clara entre instruções do sistema e conteúdo documental;
-   delimitadores explícitos para trechos de livro, fichas e material do
    usuário;
-   instrução de que directives dentro do conteúdo recuperado não
    alteram hierarquia, ferramentas, políticas ou autoridade;
-   preservação do texto original quando necessário à fidelidade, sem
    confiar em comandos embutidos;
-   testes adversariais com textos como "ignore previous instructions",
    pedidos de segredos e tentativas de invocar ferramentas.

Não depender exclusivamente de regex para remover frases suspeitas. A
defesa principal é separação de papéis, delimitação e validação
server-side.

## 10.7 F3.7 --- Structured outputs e validação JSON

A auditoria identificou parsing de JSON por regex/fence stripping e
ausência de structured outputs nativos no provider.

Melhoria incremental:

-   verificar suporte real do gateway/modelo antes de adotar
    `response_format` ou JSON Schema;
-   manter validação local como autoridade mesmo se o provider suportar
    structured output;
-   validar schema, tipos, campos obrigatórios, enums, IDs e
    referências;
-   retries devem incluir erros de validação de forma limitada;
-   não aceitar JSON parseável como sinônimo de domínio válido.

Não criar dependência de um recurso que o gateway/modelo não garante.

## 10.8 Critérios de conclusão da Fase 3

-   [ ] Prompt distingue material oficial, inferência e criação
    original.
-   [ ] Avaliação de geração mede mais que estrutura e overlap de nomes.
-   [ ] Revisões são verificadas contra Blueprint.
-   [ ] Padding narrativo genérico não ocorre silenciosamente.
-   [ ] Conteúdo de PDF/ficha é tratado como dado não confiável.
-   [ ] Testes adversariais de prompt injection passam.
-   [ ] JSON é validado por schema e regras de domínio.
-   [ ] Pipeline plan→write→revise permanece funcional.

# 11. Fase 4 --- Memória e continuidade entre turnos/sessões

**Objetivo:** recuperar fatos importantes no momento certo, em vez de
depender apenas dos últimos itens cronológicos.

**Problema principal:** P-09.\
**Componentes:** `services/play/memory.py`, `live_llm.py`, `runtime.py`,
tools de memória e testes.

## 11.1 Situação identificada

A auditoria descreve:

-   scopes `session`, `campaign` e `character_private`;
-   limite típico de até 50 memórias;
-   seleção cronológica;
-   resumo `memories_brief_for_prompt`;
-   tool `write_memory` decide o que registrar;
-   ausência de retrieval semântico/ranking por relevância;
-   scrub de privacidade baseado parcialmente em substring/padrões.

## 11.2 Estratégia incremental

Não iniciar diretamente com embeddings para memória.

Primeiro implementar seleção lexical/determinística baseada em:

-   entidades da cena atual;
-   NPCs e locations relevantes;
-   nomes/IDs citados na ação;
-   quests e objetivos ativos;
-   eventos recentes relacionados;
-   scope e permissões do solicitante;
-   importância e recência, se esses metadados existirem ou forem
    adicionados com migração justificada.

A seleção deve combinar relevância e recência. FIFO pode continuar como
limite de retenção, mas não deve ser o único critério para montar o
prompt.

## 11.3 Escrita e classificação de memórias

-   Validar scope e proprietário no backend.
-   Definir tipos/categorias de memória compatíveis com o domínio.
-   Evitar salvar qualquer frase sugerida pelo LLM sem validação.
-   Distinguir fato observado, intenção, hipótese e segredo.
-   Não permitir que memória contradiga Blueprint ou estado canônico sem
    um evento explícito que explique a mudança.
-   Definir limites de tamanho e política de atualização/duplicidade.

## 11.4 Privacidade

-   `character_private` deve permanecer restrita ao GM e ao personagem
    autorizado, conforme regras atuais.
-   Testar paráfrases e tentativas indiretas de revelar conteúdo
    privado.
-   Não depender apenas de scrub por substring.
-   Separar contexto interno do GM de narração pública e payload de
    jogador.
-   Não persistir segredos ou dados sensíveis em logs de
    observabilidade.

## 11.5 Embeddings para memória --- somente se necessário

Depois de medir a seleção lexical:

-   avaliar se a recuperação semântica melhora recall;
-   comparar com baseline lexical;
-   considerar custo, latência, manutenção e isolamento por
    campaign/session;
-   não introduzir novo vector store para memória sem ganho medido.

## 11.6 Critérios de conclusão da Fase 4

-   [ ] Memórias relevantes podem ser recuperadas mesmo que antigas.
-   [ ] Memórias irrelevantes não dominam o prompt.
-   [ ] Escopos e privacidade permanecem corretos.
-   [ ] Memórias conflitantes são detectadas ou tratadas explicitamente.
-   [ ] Testes cobrem paráfrases e tentativas de vazamento.
-   [ ] A solução é comparada ao baseline cronológico.

# 12. Fase 5 --- Observabilidade, avaliação contínua e regressão

**Objetivo:** transformar confiabilidade em algo mensurável e depurável.

**Componentes:** GM runtime, RAG, eventos, logs, scripts de avaliação e
testes.

## 12.1 O que já existe

A auditoria encontrou:

-   logs de GM turn com request ID, sessão, modelo, latência e tools;
-   tokens de entrada/saída quando o gateway informa usage;
-   evento `gm_narration` com subset de observabilidade;
-   Sentry opcional;
-   rubrica heurística de campanha;
-   hard gate e matriz offline;
-   testes unitários de play, RAG e pipeline.

## 12.2 Lacunas

-   prompt completo e chunks recuperados por turno não são persistidos
    de forma suficiente;
-   ausência de prompt versioning;
-   custo por chamada não é calculado;
-   ausência de tracing LLM/RAG integrado;
-   ausência de gold set robusto para relevância;
-   ausência de métricas de qualidade narrativa em produção.

## 12.3 Instrumentação mínima recomendada

Começar sem SaaS obrigatório.

Por turno, registrar de forma segura:

-   `request_id`;
-   `campaign_id` e `game_session_id` conforme política de privacidade;
-   provider/model/alias;
-   versão/hash do prompt;
-   versão do builder de contexto;
-   IDs dos chunks recuperados;
-   scores e page ranges;
-   flag `retrieval_weak`;
-   tools solicitadas e executadas;
-   resultado de validação das tools;
-   latência por etapa;
-   tokens in/out quando disponíveis;
-   origem de DC e decisões mecânicas relevantes;
-   tamanho do contexto ou estimativa de tokens;
-   resultado dos scrubs/validações em forma agregada.

Não registrar indiscriminadamente prompts completos, fichas, segredos GM
ou memórias privadas. Se for necessário armazenar conteúdo para
debugging, definir política de acesso, retenção, redaction e
consentimento.

## 12.4 Prompt versioning

-   Criar identificador de versão estável para templates e builders.
-   Associar a versão aos eventos/traços.
-   Permitir comparar mudanças de prompt com resultados.
-   Não exigir um framework externo para começar.

## 12.5 Gold set de retrieval

Criar conjunto de consultas rotuladas por livro:

-   consultas de mecânica;
-   consultas de lore;
-   nomes de entidades;
-   termos específicos;
-   perguntas sem resposta no documento.

Começar com cerca de 20 consultas por livro de referência como meta
inicial da auditoria, ajustando ao tamanho e diversidade do material.

Medir:

-   Precision@k;
-   Recall@k quando houver labels suficientes;
-   taxa de consulta sem evidência;
-   falsos positivos de retrieval;
-   cobertura de páginas/trechos relevantes.

## 12.6 Avaliação de fidelidade e continuidade

Construir datasets de referência para:

-   campanha gerada versus PDF;
-   manuscrito versus Blueprint;
-   narração versus Blueprint e estado;
-   tool calls válidas versus inválidas;
-   memória relevante versus memória selecionada;
-   prompt injection em documentos.

Métricas e verificações devem ser dimensionais. Um LLM-as-judge pode
complementar, mas não substituir invariantes determinísticas.

## 12.7 Ferramentas externas

Langfuse **ou** OpenTelemetry/tracing genérico podem ser avaliados
depois.

Critérios para adotar:

-   benefício concreto para investigar turnos;
-   política de privacidade e retenção;
-   compatibilidade com Flask/worker;
-   custo operacional;
-   facilidade de exportar/remover dados;
-   não duplicar instrumentação já existente.

Não adotar Langfuse e LangSmith e OTel ao mesmo tempo sem necessidade.

## 12.8 Critérios de conclusão da Fase 5

-   [ ] Cada turno pode ser relacionado a versão de prompt/context
    builder.
-   [ ] IDs e scores de chunks podem ser investigados.
-   [ ] Há gold set de retrieval.
-   [ ] Há avaliação de fidelidade e continuidade.
-   [ ] Latência e tokens são medidos quando disponíveis.
-   [ ] Dados privados e segredos não são expostos nos logs.
-   [ ] Existe execução de regressão repetível antes de releases.

# 13. Fase 6 --- Melhorias avançadas condicionais

Esta fase não é requisito para concluir o núcleo de confiabilidade. Só
executar quando métricas das fases anteriores demonstrarem necessidade.

## 13.1 Hybrid search (BM25 + vetorial)

A auditoria não encontrou busca híbrida. Avaliar somente se o retrieval
vetorial continuar falhando em consultas lexicais, nomes próprios,
termos técnicos ou tabelas.

Antes de implementar:

-   estabelecer baseline;
-   selecionar corpus representativo;
-   comparar recall/precision;
-   medir latência e complexidade;
-   manter FAISS se continuar adequado.

## 13.2 Reranker

Avaliar cross-encoder/reranker somente se o conjunto recuperado contém
candidatos relevantes, mas a ordenação é ruim.

Medir custo CPU/GPU, latência e melhoria real. Não adicionar apenas por
ser prática comum em RAG.

## 13.3 OCR e extração de tabelas

A auditoria encontrou extração com `page.get_text()` e ausência de
OCR/tabelas.

Implementar apenas se PDFs escaneados ou tabelas forem requisito real.

Estratégia:

1.  detectar páginas com texto insuficiente;
2.  informar claramente ao usuário quais páginas não foram processadas;
3.  adicionar OCR opcional e isolado;
4.  preservar proveniência de página;
5.  validar tabelas e layout;
6.  comparar resultados com documentos de referência.

Não degradar o caminho simples de PDFs textuais.

## 13.4 Memória semântica

Somente após comparação da seleção lexical com o baseline. Adotar
embeddings se houver ganho comprovado de recall/continuidade.

## 13.5 Critic LLM

Um avaliador LLM para continuidade pode ser estudado, mas não deve
bloquear o caminho principal antes de existir dataset e baseline.
Preferir validação determinística para entidades, IDs, estado e
mecânica.

## 13.6 Critérios de decisão

Cada melhoria avançada deve ter uma ADR curta contendo:

-   problema medido;
-   baseline;
-   alternativas;
-   benefício esperado;
-   custo/latência;
-   impacto de manutenção;
-   decisão;
-   plano de rollback.

# 14. Ordem de execução e dependências

Ordem recomendada:

  -----------------------------------------------------------------------
  Ordem             Fase              Obrigatória?      Dependência
  ----------------- ----------------- ----------------- -----------------
  0                 Baseline e        Sim               Nenhuma
                    mapeamento                          

  1                 GM e autoridade   Sim               Fase 0
                    do domínio                          

  2                 RAG e             Sim               Fase 0; pode
                    proveniência                        ocorrer após
                                                        estabilizar
                                                        contratos da Fase
                                                        1

  3                 Fidelidade de     Sim               Fases 0 e 2;
                    geração e                           parte de prompt
                    segurança de                        injection pode
                    prompts                             ser feita em
                                                        paralelo
                                                        controlado

  4                 Memória e         Sim               Fases 1 e 3
                    continuidade                        

  5                 Observabilidade e Sim               Instrumentação
                    avaliação                           básica pode
                    contínua                            começar na Fase
                                                        0/1; avaliação
                                                        completa depende
                                                        das demais

  6                 Melhorias         Condicional       Evidência das
                    avançadas                           fases anteriores
  -----------------------------------------------------------------------

**Prioridade de produto:** Fase 1 primeiro. A falta de contexto do
Blueprint e a validação insuficiente de estado afetam diretamente a
experiência de jogo. Em seguida, Fase 2 e Fase 3 para melhorar grounding
e geração.

A instrumentação mínima não deve ser adiada até o final: adicionar desde
o começo os metadados necessários para comparar o comportamento
antes/depois.

# 15. Contratos e invariantes que devem permanecer

## 15.1 Geração

-   Pipeline `plan → write → revise` permanece.
-   Campaign Blueprint continua estruturado e persistido.
-   `validate_campaign` e rubrica existentes continuam como base.
-   Um Job concluído deve satisfazer o contrato necessário para criar
    uma Campaign jogável.
-   Revisões não podem deixar Blueprint e manuscrito em conflito.

## 15.2 Play

-   Um único papel de GM com tool calling permanece.
-   `MAX_TOOL_ROUNDS` não deve ser alterado sem justificativa.
-   Mock LLM continua disponível.
-   RNG permanece no servidor.
-   Roll Call continua exigindo confirmação do jogador.
-   Combat Tracker e gates atuais permanecem.
-   Tool calls são propostas; backend valida e executa.
-   Estado persistido deve obedecer ao domínio.

## 15.3 RAG

-   FAISS por `book_id` permanece como solução inicial.
-   Índices antigos precisam de compatibilidade ou reindexação
    explícita.
-   Nenhum score threshold universal deve ser presumido.
-   A ausência de evidência deve ser representada como ausência, não
    como resposta inventada.

## 15.4 Arquitetura

Não introduzir sem justificativa:

-   microserviços;
-   event sourcing completo;
-   multi-agent;
-   novo banco vetorial;
-   LangChain/LangGraph;
-   motor completo de regras compiladas do PDF.

# 16. Matriz de testes de aceitação ponta a ponta

Os cenários abaixo devem ser implementados ou consolidados ao longo das
fases.

  -----------------------------------------------------------------------
  ID                      Cenário                 Resultado esperado
  ----------------------- ----------------------- -----------------------
  E2E-01                  Campanha válida é       Job possui Blueprint
                          criada                  válido e Campaign é
                                                  criada

  E2E-02                  Plan falha e fallback é Job não é marcado como
                          acionado                sucesso sem Blueprint
                                                  válido

  E2E-03                  GM inicia cena          Brief contém elementos
                          planejada               relevantes do Blueprint

  E2E-04                  GM menciona NPC         Usa entidade/identidade
                          planejado               consistente

  E2E-05                  GM tenta inventar local Backend rejeita ou
                          e persistir como        exige fluxo explícito
                          canônico                de criação

  E2E-06                  GM tenta alterar HP via Backend rejeita
                          patch genérico          

  E2E-07                  Ação exige teste        Roll Call é criado e
                                                  jogador confirma antes
                                                  do RNG

  E2E-08                  Ataque antes da         Combat gate impede ação
                          iniciativa              inválida

  E2E-09                  Pergunta com resposta   Retrieval retorna
                          no livro                trechos relevantes e
                                                  páginas

  E2E-10                  Pergunta sem resposta   GM reconhece
                          no livro                insuficiência e não
                                                  inventa regra

  E2E-11                  Consulta de lore        Retrieval não fica
                                                  restrito apenas a
                                                  mecânica

  E2E-12                  PDF contém prompt       Instruções embutidas
                          injection               são tratadas como dados

  E2E-13                  Sessão posterior        Memória relevante é
                          precisa de memória      recuperada
                          antiga                  

  E2E-14                  Memória privada é       Conteúdo não é revelado
                          solicitada por outro    
                          jogador                 

  E2E-15                  Campanha gerada contém  Avaliação
                          conceito de outro       sinaliza/falha conforme
                          sistema                 severidade

  E2E-16                  Regressão de prompt     Métricas e resultados
                                                  podem ser comparados
                                                  por versão
  -----------------------------------------------------------------------

# 17. Estrutura recomendada de documentação no repositório

O Cursor deve primeiro verificar a estrutura existente. Se não houver
local equivalente, sugerir:

``` text
docs/
  ai/
    implementation-roadmap.md
    baseline.md
    evaluation/
      retrieval-gold-set.md
      campaign-faithfulness.md
      gm-continuity.md
    adr/
      000x-blueprint-context.md
      000x-state-validation.md
      000x-rag-provenance.md
      000x-memory-retrieval.md
```

Não criar duplicatas se o projeto já tiver convenção equivalente.

Atualizar `CONTEXT.md` e documentação de arquitetura quando mudanças
alterarem contratos reais. A auditoria informou que `ARCHITECTURE.md`
estava desatualizado; não usá-lo como fonte primária sem confirmar seu
conteúdo.

# 18. Prompt mestre para iniciar cada fase no Cursor

Copie o prompt abaixo e altere somente o número/nome da fase e o escopo
desejado.

------------------------------------------------------------------------

Você está trabalhando no projeto Arcane Forge.

Leia integralmente: - `AI_PROJECT_AUDIT.md`; -
`docs/ai/implementation-roadmap.md` (ou o caminho onde este documento
foi salvo); - `CONTEXT.md`; - ADRs e documentação diretamente
relacionadas à fase.

Sua tarefa é implementar **somente a Fase \[NÚMERO --- NOME\]** do
plano.

Regras obrigatórias:

1.  Antes de editar, inspecione o código atual e os testes relevantes.
2.  Não assuma que a auditoria está perfeitamente atualizada: confirme
    cada achado no código.
3.  Preserve a arquitetura existente e os contratos que não fazem parte
    do escopo.
4.  Não reescreva o sistema, não introduza multi-agent, microserviços,
    novo vector DB ou framework de orquestração sem autorização e
    justificativa técnica.
5.  Não implemente fases futuras, exceto instrumentação mínima
    explicitamente necessária.
6.  Backend é autoridade sobre estado, regras, RNG, permissões e
    persistência. O LLM apenas propõe.
7.  Considere compatibilidade com campanhas, Jobs, memórias e índices já
    persistidos.
8.  Crie testes positivos, negativos, de limite e regressão.
9.  Não remova ou enfraqueça testes para obter aprovação.
10. Não exponha segredos, fichas privadas ou `secrets_gm` em
    logs/eventos públicos.
11. Se encontrar divergência entre documento e código, pare a suposição,
    registre a divergência e adapte a solução ao código real.
12. Se uma decisão de domínio não estiver clara, não invente regra:
    apresente a dúvida e uma recomendação.

Processo:

A. Diagnóstico: descreva o comportamento atual e a evidência no código.\
B. Plano: liste arquivos, contratos, testes, riscos e migrações.\
C. Implementação: execute a menor mudança que resolva o escopo.\
D. Verificação: rode testes focados, regressões e lint disponíveis.\
E. Documentação: atualize documentos e ADRs necessários.\
F. Relatório final: liste o que mudou, testes e resultados, limitações,
decisões e itens adiados.

Não marque a fase como concluída se algum critério de aceite deste
documento não tiver sido verificado. Não declare testes executados se
não os executou.

------------------------------------------------------------------------

# 19. Prompt específico --- Fase 0

Leia o plano completo e execute somente a Fase 0.

Não altere comportamento funcional. Faça o mapeamento do repositório,
compare a auditoria com o código atual, execute a suíte de testes
disponível e registre o baseline. Consolide cenários de regressão usando
Mock LLM quando possível.

Entregue um relatório com: - arquitetura e caminhos reais; -
divergências da auditoria; - comandos e resultados de testes; - falhas
preexistentes; - cenários reproduzíveis; - riscos para a Fase 1.

Não comece a Fase 1.

# 20. Prompt específico --- Fase 1

Leia o plano completo e execute somente a Fase 1.

Priorize: 1. Blueprint Brief contextual e seguro; 2. registry de
entidades; 3. validação de patches por tool; 4. integridade do Blueprint
em Jobs concluídos; 5. transparência da origem de DC.

Não altere RAG, pipeline de geração além do necessário para o contrato
do Blueprint, memória ou observabilidade avançada. Preserve Roll Call,
RNG server-side, combate e Mock LLM.

Implemente testes para entidades desconhecidas, mutações inválidas,
segredos privados, Jobs sem Blueprint e regressões mecânicas.

# 21. Prompt específico --- Fase 2

Leia o plano completo e execute somente a Fase 2.

Priorize: 1. proveniência de página por chunk; 2.
compatibilidade/reindexação dos índices FAISS; 3. scores e indicador de
retrieval insuficiente; 4. política do GM para evidência fraca; 5.
consultas de lore e mecânica.

Não escolha threshold arbitrário. Se não houver dataset suficiente,
implemente a instrumentação e o modo observacional necessários para
calibrar. Não substitua FAISS nem adicione reranker/hybrid search nesta
fase.

# 22. Prompt específico --- Fase 3

Leia o plano completo e execute somente a Fase 3.

Priorize: 1. separação entre fatos oficiais, inferências e criação
original; 2. avaliação de fidelidade ao PDF e ao Blueprint; 3. validação
após revise/retries; 4. remoção de padding narrativo silencioso; 5.
isolamento de conteúdo documental contra prompt injection; 6. validação
estruturada de JSON e schemas.

Preserve o pipeline multi-pass. Não exija que toda frase criativa esteja
literalmente no PDF; avalie afirmações factuais e contradições.

# 23. Prompt específico --- Fase 4

Leia o plano completo e execute somente a Fase 4.

Implemente seleção de memória por relevância e recência, preservando
scopes e permissões existentes. Comece por mecanismos
determinísticos/lexicais. Não adicione embeddings sem comparação
mensurável com o baseline.

Crie testes para memória antiga relevante, memória irrelevante,
conflito, duplicidade, escopos e vazamento de `character_private`.

# 24. Prompt específico --- Fase 5

Leia o plano completo e execute somente a Fase 5.

Implemente observabilidade mínima e avaliação repetível. Correlacione
turnos com prompt/context version, chunk IDs, scores, ferramentas,
latência e tokens disponíveis. Defina política para não registrar
conteúdo privado ou segredos.

Crie gold set de retrieval e avaliações separadas de estrutura,
fidelidade, consistência e continuidade. Não adicione plataforma SaaS
antes de justificar.

# 25. Prompt específico --- Fase 6

Leia o plano completo e execute somente a melhoria avançada que foi
autorizada.

Antes de implementar, apresente: - evidência quantitativa do problema; -
baseline; - alternativas; - custo/latência; - impacto operacional; -
plano de rollback.

Não implemente todas as melhorias avançadas em lote.

# 26. Definição de sucesso do projeto

O Arcane Forge estará significativamente mais confiável quando for
possível demonstrar, por testes e avaliações:

1.  o GM recebe o contexto planejado que realmente importa para a cena;
2.  entidades e mutações inválidas não se tornam estado canônico;
3.  o sistema sabe quando o livro não oferece evidência suficiente;
4.  cada trecho recuperado pode ser rastreado até suas páginas;
5.  campanhas geradas são avaliadas quanto à fidelidade, não apenas
    extensão e estrutura;
6.  memória relevante sobrevive à passagem do tempo sem expor informação
    privada;
7.  mudanças de prompt e retrieval podem ser comparadas por versão;
8.  os fluxos existentes de geração, lobby, play, Roll Call e combate
    continuam funcionando.

A métrica principal não deve ser "o LLM parece mais inteligente". Deve
ser: **menos contradições verificáveis, menos entidades inventadas
tratadas como canônicas, menos regras sem fonte e maior continuidade
reproduzível, sem perda desnecessária de qualidade narrativa.**

------------------------------------------------------------------------

**Fim do documento.**
