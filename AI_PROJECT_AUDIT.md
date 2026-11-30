# Auditoria Técnica de Aplicação de IA — Arcane Forge (RPG Campaign Engine)

**Projeto:** `python-gerador-inteligente-RPG` (backend) + `pdf-translate-vue` (frontend, fora do escopo detalhado deste documento)  
**Data da auditoria:** 2026-11-28  
**Escopo:** análise estática do código e da documentação versionada; **nenhuma alteração** foi feita no sistema.  
**Limitação:** esta auditoria não executou jobs live com LLM/9router nem medições empíricas de alucinação; hipóteses empíricas estão na seção 15.

---

## 1. Resumo executivo

O Arcane Forge é um monólito Flask + worker Redis que (1) indexa PDFs de regras em FAISS, (2) gera um manuscrito Markdown e um **Campaign Blueprint** estruturado via pipeline multi-pass com LLM, e (3) permite jogar a campanha com um **Game Master Runtime** que combina tool calling, dice/RNG no servidor, Roll Call, combate leve, memória por escopo e TTS opcional.

A arquitetura de play já separa bem **autoridade mecânica** (dados, RNG, Roll Call, combate) do **LLM** (narração + proposta de tools). A geração de campanhas já tem plano JSON, rubrica heurística e gate de qualidade. Isso é uma base sólida — **não** exige reescrita.

Os principais riscos de confiabilidade vêm de lacunas de **grounding**, não de ausência total de controles:

1. **No play, o Blueprint completo quase não entra no prompt do GM** — só título/tom/premise (e opening brief). NPCs, fronts, mistérios e sessões planejadas ficam fora do contexto efetivo do modelo.
2. **RAG é só busca vetorial**, sem limiar de relevância, sem híbrido/rerank, sem metadados de página após o `clean_text`, e sem recusa explícita quando o retrieval é fraco.
3. **Validação de qualidade da geração é estrutural/heurística** (seções, contagem de palavras, overlap de nomes), não fidelidade factual ao PDF.
4. **O LLM pode mutar Campaign State** (`update_world_state`, `update_character`, `update_quest`, `write_memory`) sem validação contra o Blueprint.
5. **Memória de continuidade** é lista cronológica truncada, sem retrieval semântico e com scrub frágil de knowledge privada.
6. **Observabilidade de LLM/RAG** existe em logs estruturados básicos, mas não há prompt versioning, tracing de chunks usados no play, nem avaliação contínua tipo RAGAS.

**Veredito:** o fluxo principal funciona por design intencional (pipeline + tools). Alucinações e desvios do plano são **plausíveis e parcialmente explicados pela implementação**, especialmente na narração ao vivo. Melhorias incrementais em grounding do Blueprint, retrieval e validação de estado devem reduzir a maior parte dos sintomas relatados sem reescrever o projeto.

---

## 2. Visão geral da arquitetura atual

### 2.1 Processos

| Processo | Papel |
|---|---|
| `app.py` (Flask / Gunicorn) | Auth Clerk, upload, enqueue de jobs, dashboard, REST de campaigns/sessions, WebSocket (`flask-sock`), rotas `/rag` de desenvolvimento |
| `worker.py` | Consome filas Redis → `process_campaign_generation` |
| Frontend Vue (`pdf-translate-vue`) | Wizard de geração, dashboard, lobby/play (não auditado linha a linha aqui) |

### 2.2 Camadas de domínio

| Camada | Responsabilidade |
|---|---|
| **Geração (Job)** | PDF → BookIndex/FAISS → sheets → pack context → plan/write/revise → Markdown + `blueprint_json` |
| **Play Application** | `Campaign` a partir do Job; `GameSession` lobby/active; players/claims |
| **Game Master Runtime** | Um “flight” por ação: context → LLM+tools → scrub → persist state → eventos → TTS |
| **Voz** | STT/TTS (mock / 9router / ElevenLabs); Voice Director não altera regras |

### 2.3 Separação LLM vs backend (estado atual)

| Determinístico (backend) | Sob proposta / autonomia do LLM |
|---|---|
| Upload, validação PDF, fingerprint, chunk/embed/index | Planejamento JSON da campanha |
| Packing de contexto RAG (orçamento, dedup) | Expansão do manuscrito e revisão seletiva |
| Gate `validate_campaign` / rubrica heurística | Interpretação da ação do jogador |
| RNG de dados, Roll Call, resolução de sucesso | Escolha de tools e DCs (parcialmente normalizados) |
| Tracker de combate (HP via tools, iniciativa) | Narração pública |
| Persistência de state/events/memories | Conteúdo de `update_*` / `write_memory` |
| Scrubs pós-narrativa (privacidade, agency, totais) | — |

### 2.4 Nota sobre `ARCHITECTURE.md`

`ARCHITECTURE.md` descreve um estado **anterior** (sem Alembic, sem play, plan descartado). O código atual já possui Alembic, `Campaign`/`GameSession`/`Memory`, Blueprint persistido e GM Runtime. Preferir `GLOSSARY.md`, ADRs em `docs/adr/` e este documento para o estado real.

---

## 3. Diagramas dos fluxos principais

### 3.1 Geração de campanha (Job)

```mermaid
flowchart TD
  A[Upload PDF + params + sheets] --> B[S3 + Redis queue]
  B --> C[worker: process_campaign_generation]
  C --> D[ensure_indexed: fingerprint → extract → chunk → embed → FAISS]
  C --> E[parse_character_sheet via LLM]
  D --> F[pack_campaign_context: 4 lanes]
  E --> G[generate_campaign_markdown]
  F --> G
  G --> H[Plan JSON]
  H --> I[Overview + Sessions + Support]
  I --> J[evaluate_rubric + revise]
  J --> K[validate_campaign hard gate]
  K --> L[S3 Markdown + Job.blueprint_json + book_id]
```

### 3.2 Create Campaign → Play

```mermaid
flowchart TD
  J[Job completed] --> C[create_campaign_from_job]
  C --> BP[Campaign.blueprint_json copy]
  C --> RO[CampaignCharacter roster]
  BP --> S[GameSession LOBBY]
  RO --> S
  S --> CL[claim + ready + start]
  CL --> OP[deliver_session_opening]
  OP --> PLAY[player_action / WS]
  PLAY --> GM[run_gm_flight]
  GM --> T[tools: lookup / roll / state / combat]
  GM --> N[narration scrub + events + TTS]
```

### 3.3 Game Master Runtime (um flight)

```mermaid
sequenceDiagram
  participant P as Player
  participant API as Flask/WS
  participant GM as run_gm_flight
  participant RAG as retrieve_gm_rules / lookup_rules
  participant LLM as LiveGMLLM / Mock
  participant Tools as execute_tool
  participant DB as Postgres/SQLite

  P->>API: player_action
  API->>GM: run_gm_flight
  GM->>DB: load Campaign State, Blueprint, sheets, memories
  GM->>RAG: scoped excerpts (top_k≤4)
  GM->>LLM: complete_turn(context)
  loop até MAX_TOOL_ROUNDS=3
    LLM-->>GM: tool_calls + narration
    GM->>Tools: execute_tool (server RNG/state)
    Tools-->>LLM: tool results (continue_with_tools)
  end
  GM->>GM: scrub narration / ensure Roll Call speech
  GM->>DB: persist state + GameEvent
  GM-->>P: narration + state_patch (+ audio)
```

---

## 4. Tecnologias utilizadas

| Área | Tecnologia |
|---|---|
| API | Python, Flask 3, flask-sock, Flask-CORS, Gunicorn |
| Auth | Clerk JWT (`services/auth.py`); modo dev |
| DB | SQLAlchemy 2, Alembic, PostgreSQL (prod) / SQLite (dev) |
| Filas | Redis (pending/priority/processing) |
| Object storage | AWS S3 (PDFs, manuscript `.md`) |
| PDF | PyMuPDF (`fitz`) |
| Embeddings | `sentence-transformers` — default `paraphrase-multilingual-MiniLM-L12-v2` |
| Vector store | FAISS `IndexFlatIP` em disco (`RAG_INDEX_DIR/{book_id}/`) |
| LLM gateway | 9router OpenAI-compatible (`services/llm_client.py`) |
| Fingerprint | SHA-256 + aHash/dHash/pHash/wHash (`imagehash`, Pillow) |
| TTS | ElevenLabs SDK / 9router / mock |
| Observabilidade | logging estruturado; Sentry opcional |
| Testes | pytest, ruff |

**Não encontrados no código:** LangChain/LlamaIndex, Pinecone/Weaviate/Chroma, BM25/hybrid, reranker, Langfuse/LangSmith, OpenTelemetry LLM, RAGAS/DeepEval, structured outputs nativos (`response_format` / JSON Schema no provider), motor de regras compilado, event sourcing completo.

---

## 5. Auditoria do RAG

### 5.1 Ingestão

| Etapa | Implementação | Evidência |
|---|---|---|
| Recebimento | Upload PDF (magic bytes), S3, job Redis | `app.py`, `tasks/campaign_tasks.py` |
| Formatos | **Somente PDF** | `ALLOWED_EXTENSIONS = {'pdf'}` |
| Extração | `page.get_text()` por página, marcadores `--- Página N ---` | `services/rag/pdf_text.py` |
| Tabelas/imagens/OCR | **Não** — texto nativo apenas; scans falham com “Insufficient text” | `docs/en/08-limits.md`, `indexer.py` |
| Limpeza | Remove marcadores de página; colapsa whitespace; remove linhas ≤80 chars repetidas ≥3× (headers/footers) | `clean_text` |
| Chunking | Parágrafos → buffer 500–800 tokens (tokenizer do embedding), overlap 100 | `services/rag/chunking.py`, `RAG_*` env |
| Metadados de chunk | `id`, `text`, `token_count`, `char_start` — **sem page number** (marcadores removidos antes) | `chunking.py` + `clean_text` |
| Dedup de livros | SHA-256, perceptual Hamming, `text_sha256` → reuso de `book_id` | `fingerprint.py`, `book_registry.py` |
| Persistência índice | `index.faiss` + `chunks.json` + `meta.json` + row `book_indexes` | `faiss_store.py`, `entities.BookIndex` |

### 5.2 Embeddings e armazenamento

- Modelo: `RAG_EMBED_MODEL` (default MiniLM multilingual).
- Vetores L2-normalizados; busca por inner product (= cosseno).
- Separação: **um índice por `book_id`**, não por usuário/campanha. Campanhas apontam `Campaign.book_id`.
- Atualização/remoção: `force=True` rebuild; não há API de delete de índice no fluxo de produto auditado.
- Filtragem por metadados na busca: **ausente** (só top-k por similaridade).

### 5.3 Recuperação

| Aspecto | Realidade |
|---|---|
| Tipo | Vetorial puro (FAISS) |
| Geração | `retrieve_coverage` — 4 lanes (`setting`, `mechanics`, `lore`, `theme`) + 2 opening chunks | 
| Play | `retrieve_gm_rules` / `lookup_rules` — query mecânica + ação; `top_k` capped em **4** |
| Top-K geração | `RAG_TOP_K` default 8; retry 16 se abaixo do floor |
| Reranking | Não |
| Híbrido lexical | Não |
| Limiar de score | Não — qualquer vizinho é aceito |
| “Não encontrei” | Geração falha se `chunks_used <= 0`; no play, lista vazia vira `"(no rule excerpts retrieved)"` e o LLM continua |

Queries de mecânica são **templates fixos por preset** (`dnd5e`, `pf2e`, `gurps`, …), não expansões LLM — boa escolha de custo/controle (`retrieval.py`).

### 5.4 Construção do contexto (geração)

`pack_lanes` / `pack_campaign_context`:

- Dedup Jaccard 0.7.
- Pelo menos 1 chunk por lane não vazia; preenche floor→ceiling por complexidade.
- Formata seções markdown com scores.
- Extrai `key_terms` por regex de palavras capitalizadas (vieses conhecidos — nomes em minúscula subdetectados).

Distinção regras oficiais vs campanha vs gerado: **no pack de geração só entra o livro**. No play, regras vêm do BookIndex; Blueprint/State/memories são canais separados — mas o prompt do GM **subutiliza** o Blueprint (ver §7–§8).

Isolamento entre campanhas: índices por `book_id` (livros compartilháveis); estado/memórias por `campaign_id` / `game_session_id`. Risco de mistura entre campanhas do **mesmo livro** no RAG de regras (esperado); não há RAG de manuscritos de outras campanhas.

### 5.5 Pontos que provocam recuperação inadequada

1. Chunks grandes (500–800) misturam mecânica e lore no mesmo embedding.
2. Sem page provenance → difícil citar/auditar trecho.
3. Sem score threshold → trechos irrelevantes entram no prompt.
4. `key_terms` capitalizados → grounding frágil para ambientações sem Title Case.
5. Play usa query enviesada a mecânica; lore/plot do livro quase não é recuperado durante a sessão.

---

## 6. Auditoria dos prompts e LLMs

### 6.1 Cliente LLM

Arquivo: `services/llm_client.py`

- Endpoint: `{NINEROUTER_URL}/v1/chat/completions`
- Funções: `complete()` (single-turn user) e `chat_completion()` (messages + tools opcionais)
- Temperatura default env `LLM_TEMPERATURE` (**0.7**)
- `max_tokens` default 8192; timeout geração 600s; GM 90s; retries geração 3 / GM 1
- Modelos: `LLM_MODEL*` / `model_for_complexity` (simples→lite, mediana→flash, complexa→pro) — todos podem apontar para o mesmo alias `my-combo`
- Sem `response_format` / JSON Schema; tool schemas OpenAI-compat em `openai_tool_definitions()` com tipos majoritariamente `string`
- Logs: `purpose`, `model`, `latency_ms`, `prompt_tokens`, `completion_tokens`

### 6.2 Catálogo de chamadas relevantes

| ID | Responsabilidade | Onde | Modelo / params | Formato | Validação |
|---|---|---|---|---|---|
| G1 | Plan JSON da campanha | `build_plan_prompt` → `generate_campaign_markdown` | complexity tier, temp 0.7 | JSON texto | `parse_json_object` + `normalize_plan` + `plan_is_structurally_complete`; até 2 tentativas |
| G2 | Overview/hook | `build_overview_prompt` | idem | Markdown H2 | Rubrica depois |
| G3 | Cada Manuscript Session | `build_session_prompt` + retrieve extra | idem | Markdown | Rubrica |
| G4 | Apêndices (NPCs, endings…) | `build_support_prompt` | idem | Markdown | Rubrica |
| G5 | Revisão seletiva | `build_revise_prompt` | idem | Markdown seção | Reavalia rubrica (máx 2) |
| G6 | Retry de qualidade | `build_expand_retry_prompt` | idem | Markdown full | `validate_campaign` |
| G7 | Fallback single-pass | `build_campaign_prompt` | idem | Markdown | Se plan falha — **sem blueprint_seed** |
| S1 | Parse ficha | `parse_character_sheet` | lite, temp **0.2** | JSON | Parse frouxo; fallback raw text |
| P1 | GM turn | `LiveGMLLM.complete_turn` | temp **0.4**, max 1024, tools | tool_calls + texto/JSON voz | `validate_tool_calls`; tools server-side |
| P2 | Continuidade tools | `continue_with_tools` | idem | idem | Máx 3 rounds |
| P3 | Narração pós-tools | `narrate_after_tools` | temp **0.5**, max 512, sem tools | texto | Scrubs runtime |
| P4 | Session opening | `deliver_session_opening` | provider GM | narração + `update_world_state` | Opening brief grounded |

System prompts longos e detalhados no GM (`live_llm.py`) — hierarquia razoável (combat order, Roll Call, grounding literal), mas **muito dependentes de linguagem natural** e potencialmente contraditórios sob pressão de contexto truncado.

### 6.3 Problemas de engenharia de prompts (confirmados)

1. **Documento do usuário misturado com instruções** — book excerpts e sheet text entram no mesmo canal user/system sem delimitadores anti-injection (`BOOK EXCERPTS:` / `SHEET TEXT:`).
2. **Ausência de structured outputs do provider** — JSON do plan e da ficha são extraídos por regex/fence strip.
3. **Instrução “invent a setting that obeys those rules”** no planner quando o livro é sobretudo mecânico (`build_plan_prompt`) — autoriza criação fora do material quando o RAG de setting é fino.
4. **Temperatura 0.7 na geração** aumenta variância criativa vs fidelidade.
5. **Sem recusa grounded** (“se não estiver nos excerpts, diga que não sabe”) no play — o modelo narra mesmo com `rules_excerpts` vazios.
6. Tool JSON schema frouxo (`additionalProperties: True`, quase tudo `string`) — facilita args malformados (há validação parcial no executor).

Segredos/API keys: lidos de env; **não** reproduzidos aqui.

---

## 7. Auditoria da geração de campanhas

### 7.1 Pipeline (`tasks/campaign_tasks.py` + `services/campaign_pipeline.py`)

Ordem real:

1. Download/validate PDF  
2. `ensure_indexed`  
3. Sheets opcionais → LLM JSON → `Job.character_sheets`  
4. `pack_campaign_context` (+ re-pack se `detect_system_heuristic` muda preset)  
5. `generate_campaign_markdown`: **plan → overview → sessions (com retrieve por sessão) → support → rubric revise**  
6. `validate_campaign` + heal headings + até 2 quality retries  
7. Upload Markdown S3; persist `blueprint_seed` em `Job.blueprint_json`; `book_id`

### 7.2 Blueprint (plano estruturado)

Schema em `PLAN_JSON_INSTRUCTIONS` / `normalize_plan`: title, premise, factions, npcs, locations, fronts, mysteries, sessions/scenes/choices, endings, `secrets_gm`, `grounded_terms`, `rules_to_use`.

- Persistido no Job e copiado para `Campaign.blueprint_json` em `create_campaign_from_job`.
- Completude estrutural: mínimos por complexidade (`COMPLEXITY_SPEC`).
- **Padding determinístico:** `_ensure_session_choices` e approaches default genéricos podem **inventar forks** se o LLM omitir — melhora estrutura, piora fidelidade semântica.

### 7.3 Consistência entre etapas

Pontos fortes:

- Writers recebem `state_digest` e instrução “Use ONLY names from the campaign state”.
- Rubrica compara overlap de nomes do state no markdown (`campaign_eval.py`).
- Hard gate exige seções, word count, e fração de `key_terms`.

Pontos fracos:

- Fallback `fallback-full` **descarta** blueprint (`blueprint_seed = None`) → Create Campaign falha depois (`missing_blueprint`) ou nunca cria playable campaign.
- Revisões e quality retries podem divergir do plan sem revalidar o JSON.
- Consistency da rubrica = **overlap de strings**, não entailment com PDF (`docs/en/08-limits.md` confirma).
- Manuscript Sessions posteriores só veem sumário curto das anteriores (`previous[-3:]`), não o texto completo — risco de contradizer detalhes.

### 7.4 Influência das fichas

Sheets entram no plan/prompts como bloco de PCs; `validate_campaign` penaliza leve ausência de nomes. Extração tipada (`ability_scores`, `skills`, `modifiers`) existe e é usada no play; na geração ainda há forte dependência de prosa.

---

## 8. Auditoria da narração

### 8.1 Entrada e interpretação

- Ação textual (ou STT → texto) entra em `run_gm_flight` / rotas de sessions.
- Não há parser determinístico de intent: o **LLM interpreta** `player_action_literal`.
- Há hardening recente: grounding literal no system prompt + testes (`agency.py`, issue `02-grounding-narration`).

### 8.2 Regras, testes e combate

| Mecânica | Quem decide | Quem executa |
|---|---|---|
| Consultar livro | LLM chama `lookup_rules` (incentivado) | FAISS server-side |
| Pedir teste de PC | LLM `request_roll` | Server cria pending; player confirma; RNG server |
| Dados ocultos NPC | LLM `roll_dice` / `perform_check` | Server RNG |
| DC / modifier | LLM propõe; `normalize_roll_call` ajusta | Soft-fill DC=15 para `dnd5e` se omitido |
| Combate | LLM `begin_combat`… | State machine leve em `combat.py` + gates |

**Não existe** motor de regras compilado a partir do PDF. Procedures vêm de retrieval + preset heurístico (`mechanics_profile.py`).

### 8.3 Autonomia excessiva do LLM (confirmada em parte)

Separação desejável (interpretação → validação regras → mecânica → estado → narração) **existe parcialmente**:

1. Interpretação: LLM  
2. Validação regras: fraca (retrieval opcional + gates de combate/Roll Call)  
3. Mecânica: server quando tools corretas são usadas  
4. Estado: server persiste, mas **conteúdo do patch é do LLM**  
5. Narração: LLM + scrubs

Se o modelo **não** chama tools, pode narrar sucesso/fracasso ou inventar consequências — mitigações: prompts, `scrub_dice_totals_from_narration` (só em `roll_resolution`), combat gates em `request_roll`.

### 8.4 Blueprint no play — gap crítico

Em `LiveGMLLM._build_messages`, do blueprint só vão tipicamente:

- `blueprint_title`, `blueprint_tone` (200 chars)
- `campaign_overview` / premise (500)
- `campaign_start_hook` (opening)

**Não** são injetados no user JSON: listas de NPCs, locations, fronts, mysteries, `secrets_gm`, sessões, endings. O objeto `blueprint` completo está no `context` do runtime, mas é **descartado** na montagem das messages.

Isso alinha diretamente com sintomas: “elementos fora do planejamento”, “inconsistências com a campanha gerada”.

---

## 9. Auditoria da memória e continuidade

### 9.1 Camadas (`services/play/memory.py`)

| Scope | Persistência | Uso |
|---|---|---|
| `session` | `memories` + `game_session_id` | GM + player da sessão |
| `campaign` | `campaign_id` | Contínuo entre sessões |
| `character_private` | + `character_id` | GM vê tudo; player só o próprio |

- Limite típico: 50 itens, ordem cronológica (sem embedding / sem ranking por relevância à ação).
- Injeção no prompt: `memories_brief_for_prompt` (resumo).
- Escrita: tool `write_memory` (LLM decide o quê).

### 9.2 Campaign State (`services/play/gm/state.py`)

Campos: `scene`, `location`, `npc_flags`, `clocks`, `notes`, `last_dice`, `pending_check`, `quests`, `characters`, `combat`.

- Soft schema: `load_state` só mantém chaves conhecidas.
- Sem state machine de quests/cenas além do combate.
- Event log `game_events` com seq — bom para auditoria/replay parcial; **não** é event sourcing reconstruindo estado.

### 9.3 Continuidade narrativa — riscos

1. Memórias irrelevantes antigas competem com fatos recentes (FIFO truncado).  
2. Scrub de privacidade: substring/`[A-Z0-9]{4,}` — fácil vazar paráfrases.  
3. Sem recuperação de “o que o Blueprint disse sobre este NPC”.  
4. Manuscript completo só é usado no **opening** (se S3 disponível), não a cada turno.

---

## 10. Auditoria de consistência e regras de domínio

### 10.1 O que já é determinístico

- Claim de personagem, lobby rules, um GameSession ativo por campaign (índice parcial).  
- Roll Call: um pending; PC confirmation; alternatives estruturadas.  
- Combate: iniciativa obrigatória antes de ataque; `apply_harm` usa amount informado (espera-se do dice).  
- `validate_tool_calls` descarta tools desconhecidas/args não-objeto.  
- Authz básica em tools sensíveis (character claimed).

### 10.2 O que o LLM pode alterar sem validação de domínio

| Tool | Validação |
|---|---|
| `update_world_state` | Tipos básicos; **não** checa se location/NPC ∈ Blueprint |
| `update_character` | Character existe/claimed; **fields arbitrários** no blob de state |
| `update_quest` | Cria quest_id livre |
| `write_memory` | Scope válido; conteúdo livre |
| `create_event` | type livre |
| Narração | Pós-processamento limitado |

JSON Schema / Structured Outputs / state machines de campanha / HITL de conteúdo: **não** no caminho crítico (exceto confirmação humana do Roll Call — excelente precedente HITL mecânico).

### 10.3 Necessidade real vs overengineering

| Necessidade real | Overkill agora |
|---|---|
| Injetar slice relevante do Blueprint no GM | Event sourcing completo |
| Validar nomes de NPC/location contra registry | Motor DSL de todas as regras do PDF |
| Threshold + “insufficient context” no RAG | Multi-agent crew |
| Schema rígido em patches de state | Microsserviços |
| Eval de faithfulness offline | Substituir FAISS por cloud vector DB só por moda |

---

## 11. Auditoria de agentes e orquestração

**Não há multi-agent architecture.** Há um único papel GM com loop de tools:

- `MAX_TOOL_ROUNDS = 3`
- Lookup tools podem adiar outras tools e forçar `continue_with_tools`
- Provider configurável: `GM_LLM_PROVIDER=mock|9router` (`provider.py`)
- Mock LLM para testes determinísticos

Workflow determinístico de geração (plan→write→revise) é **mais apropriado** que agentes autônomos para onboarding — e já é o desenho. No play, tool-calling single-agent é adequado; introduzir múltiplos agentes sem grounding pioraria custo e inconsistência.

Controle de tokens: caps em excerpts/tool results (`[:6000]`, `[:4000]`, sheets truncados); sem budget global por sessão além de rate limits (`PLAY_ACTION_RATE_*`).

---

## 12. Observabilidade e avaliação

### 12.1 O que existe

| Capacidade | Status |
|---|---|
| Log GM turn (`request_id`, session, model, latency, tools) | Sim |
| Tokens in/out acumulados no live LLM | Sim (se o gateway reportar `usage`) |
| Evento `gm_narration` com subset de observability | Sim |
| Sentry | Opcional |
| Rubrica heurística de campanha | Sim (`campaign_eval.py`) |
| Hard gate + offline matrix docs | Sim (`scripts/eval_reference_campaigns.py`, `docs/en/07-evaluation.md`) |
| Testes unitários amplos de play/RAG/pipeline | Sim (`tests/`) |

### 12.2 O que falta

| Capacidade | Status |
|---|---|
| Persistir prompt completo + chunks recuperados por turn | Não (só logs parciais) |
| Prompt versioning | Não |
| Custo $ por chamada | Não |
| Langfuse / LangSmith / OTel GenAI | Não |
| RAGAS / DeepEval / faithfulness metrics | Não |
| Testes de retrieval quality com gold set | Parciais (unitários, não gold labels de relevância) |
| Métricas de qualidade narrativa em produção | Não |

Dado o estágio portfolio/personal, **não** é obrigatório adotar todas as ferramentas; um tracing mínimo (prompt hash, chunk_ids, scores) + eval offline de faithfulness já fechariam o maior buraco.

---

## 13. Problemas confirmados

### A. Problemas confirmados pela implementação

---

**P-01 — Blueprint subutilizado no GM live**  
- **Categoria:** Context Engineering / Continuidade  
- **Arquivos:** `services/play/gm/live_llm.py` (`_build_messages`), `services/play/gm/runtime.py`  
- **Evidência:** user payload só inclui `blueprint_title` / `tone` / premise truncada; NPCs/fronts/sessions do Blueprint não são serializados.  
- **Explicação:** o modelo narra com State + memories + regras curtas, sem a “bíblia” estruturada da campanha.  
- **Sintoma:** elementos fora do plano; NPCs/locais novos; arcos esquecidos.  
- **Gravidade:** crítica · **Probabilidade:** alta · **UX:** alta  
- **Solução:** injetar *slice* recuperado do Blueprint (NPCs/locations/fronts da cena atual + secrets_gm filtrados); opcional retrieval textual no blueprint.  
- **Complexidade:** média  

---

**P-02 — RAG sem limiar de relevância nem recusa**  
- **Categoria:** RAG  
- **Arquivos:** `faiss_store.search`, `rag_context.py`, `live_llm.py`  
- **Evidência:** resultados sempre top-k; play continua com “(no rule excerpts retrieved)”.  
- **Sintoma:** regras inventadas; DCs/procedimentos genéricos.  
- **Gravidade:** alta · **Probabilidade:** alta  
- **Solução:** score floor; flag `retrieval_weak`; prompt de abster-se / pedir `lookup_rules` com query melhor; fallback preset explícito.  
- **Complexidade:** baixa–média  

---

**P-03 — Chunks sem proveniência de página**  
- **Categoria:** RAG / Observabilidade  
- **Arquivos:** `pdf_text.clean_text`, `chunking.py`  
- **Evidência:** marcadores de página removidos antes do chunk; metadata sem `page`.  
- **Sintoma:** impossível auditar “de onde veio”; difícil debugar alucinação vs retrieval.  
- **Gravidade:** média · **Probabilidade:** alta  
- **Solução:** preservar `page_start/page_end` por chunk.  
- **Complexidade:** média  

---

**P-04 — Qualidade de geração ≠ fidelidade ao PDF**  
- **Categoria:** Avaliação  
- **Arquivos:** `campaign_quality.py`, `campaign_eval.py`  
- **Evidência:** gates por word count/seções/overlap de `key_terms` capitalizados; docs admitem “Consistency is name overlap”.  
- **Sintoma:** campanha “passa” e ainda inventa lore.  
- **Gravidade:** alta · **Probabilidade:** alta  
- **Solução:** checagens de faithfulness (termos/procedimentos do índice); fail em tropes de sistema errado.  
- **Complexidade:** média–alta  

---

**P-05 — Mutações de estado sem validação de domínio**  
- **Categoria:** Consistência / Autoridade  
- **Arquivos:** `tools.py` (`update_world_state`, `update_character`, `update_quest`)  
- **Evidência:** patches livres em dicts.  
- **Sintoma:** inventário/HP/flags incoerentes; locais inventados viram “verdade”.  
- **Gravidade:** alta · **Probabilidade:** média–alta  
- **Solução:** allowlist de campos; validar nomes contra Blueprint registry; HP só via combat tools.  
- **Complexidade:** média  

---

**P-06 — Soft-fill de DC (dnd5e)**  
- **Categoria:** Regras  
- **Arquivos:** `mechanics_profile.choose_dc`  
- **Evidência:** se DC omitido e preset dnd5e → DC 15 (`preset_scale`), mesmo sem trecho do livro.  
- **Sintoma:** dificuldades “canônicas” inventadas.  
- **Gravidade:** média · **Probabilidade:** alta (em mesas 5e)  
- **Solução:** exigir DC do model+RAG ou marcar `dc_source` na UI; não silenciar.  
- **Complexidade:** baixa  

---

**P-07 — Fallback de geração sem Blueprint**  
- **Categoria:** Pipeline  
- **Arquivos:** `campaign_pipeline.generate_campaign_markdown`  
- **Evidência:** se plan falha → `pipeline=fallback-full`, `blueprint_seed=None`.  
- **Sintoma:** Job pode completar Markdown mas Create Campaign bloqueia; ou play sem plano.  
- **Gravidade:** alta · **Probabilidade:** média  
- **Solução:** extrair blueprint a posteriori do markdown / falhar o job se blueprint ausente.  
- **Complexidade:** média  

---

**P-08 — Padding genérico no normalize_plan**  
- **Categoria:** Consistência  
- **Arquivos:** `campaign_schema._ensure_session_choices`, approaches default  
- **Evidência:** choices/approaches inventados deterministicamente.  
- **Sintoma:** forks genéricos desconectados do livro.  
- **Gravidade:** média · **Probabilidade:** média  
- **Solução:** falhar incomplete em vez de pad; ou marcar campos `synthetic=true`.  
- **Complexidade:** baixa  

---

**P-09 — Memória sem retrieval relevante**  
- **Categoria:** Memória  
- **Arquivos:** `memory.py`, `live_llm.py`  
- **Evidência:** últimos N cronológicos.  
- **Sintoma:** esquecimento seletivo; ruído no contexto.  
- **Gravidade:** média · **Probabilidade:** alta em sessões longas  
- **Solução:** filtrar por keywords da cena/ação; embeddings opcionais depois.  
- **Complexidade:** média  

---

**P-10 — Prompt injection a partir de PDFs/fichas**  
- **Categoria:** Segurança / Prompting  
- **Arquivos:** `prompt_templates.py`, `sheet_extraction.py`, packers  
- **Evidência:** texto do documento concatenado sem sandbox de papel.  
- **Sintoma:** instruções hostis no PDF alteram comportamento do modelo.  
- **Gravidade:** média · **Probabilidade:** baixa–média  
- **Solução:** delimitadores + instrução de ignorar directives no retrieved text; strip de padrões “ignore previous”.  
- **Complexidade:** baixa  

---

**P-11 — Extração PDF limitada (sem OCR/tabelas)**  
- **Categoria:** RAG  
- **Arquivos:** `pdf_text.py`  
- **Evidência:** só `get_text()`; limits docs.  
- **Sintoma:** livros escaneados/tabelas de armas → contexto vazio ou incompleto.  
- **Gravidade:** alta **quando** o PDF é scan · **Probabilidade:** depende do corpus  
- **Solução:** detectar texto insuficiente cedo; OCR opcional; parsers de tabela se necessário.  
- **Complexidade:** alta (OCR)  

---

**P-12 — Tool schemas frouxos / tipos string**  
- **Categoria:** Tool calling  
- **Arquivos:** `tools.openai_tool_definitions`  
- **Evidência:** properties tipadas como string; `additionalProperties: True`.  
- **Sintoma:** args inválidos; retries; comportamento errático.  
- **Gravidade:** média · **Probabilidade:** média  
- **Solução:** JSON Schema tipado (int/object/array) alinhado ao executor.  
- **Complexidade:** baixa–média  

---

## 14. Riscos arquiteturais

**R-01 — Acoplamento geração ↔ play via JSON livre**  
Blueprint é um blob Text; não há versão de schema migrada. Evoluir campos quebra campanhas antigas silenciosamente.

**R-02 — FAISS em disco local no worker**  
Multi-instância / novo host sem volume compartilhado → `book_id` no DB sem índice. Risco operacional de retrieval vazio no play.

**R-03 — WebSocket single-instance**  
Documentado (ADR); GM flights + hub in-memory não escalam horizontalmente sem sticky/redis pubsub.

**R-04 — Monetização residual**  
Credits/Stripe ainda no modelo/env apesar de ADR “no monetization” — ruído de domínio, não causa direta de alucinação.

**R-05 — `ARCHITECTURE.md` desatualizado**  
Risco de agentes/humanos tomarem decisões sobre um sistema que já mudou.

**R-06 — Dependência de presets mecânicos**  
Sistemas fora da lista caem em `generic`; procedures erradas (D&D-ismos em jogos narrativos).

**R-07 — Temperatura alta na geração + criatividade autorizada**  
Combinação favorece campanhas “boas de ler” mas menos fiéis.

---

## 15. Hipóteses a validar

> Não são fatos. Requerem testes live, gold sets ou telemetria.

| ID | Hipótese | Como validar |
|---|---|---|
| H-01 | A maior parte dos desvios em play vem de P-01 (Blueprint truncado), não do RAG de regras | A/B: injetar digest de NPCs/locations; medir menções a nomes do Blueprint |
| H-02 | Scores FAISS medianos (<0.3–0.4) correlacionam com invenção de regras | Logar scores; amostrar turns com score baixo |
| H-03 | Quality retries aumentam word count mas reduzem grounding | Comparar `key_terms` hit-rate pré/pós retry |
| H-04 | Sheet parse LLM erra modifiers com frequência material | Dataset de fichas → diff vs gold |
| H-05 | Scrub de private knowledge falha sob paráfrase | Testes adversariais de narração |
| H-06 | Jogadores percebem “esquecimento” após ~N turns pela janela de memories | Telemetria de tamanho de contexto + survey |
| H-07 | Combat gates cobrem PT/EN mas falham em outras formulações | Corpus de ações hostis multilíngue |

---

## 16. Recomendações priorizadas

### P0 — Integridade / confiabilidade imediata

| Melhoria | Problema | Alterações | Componentes | Tech | Benefício | Riscos | Done when |
|---|---|---|---|---|---|---|---|
| **Blueprint slice no GM** | P-01 | Montar `blueprint_brief` (NPCs, locations, fronts, session atual, secrets filtrados) e incluir no user JSON; cap tokens | `live_llm.py`, `runtime.py`, opening | — | Continuidade com o plano | Prompt maior/custo | Testes: nomes do Blueprint aparecem no context; mock GM os reutiliza |
| **Fail closed sem Blueprint** | P-07 | Job SUCCESS só com `blueprint_json`; ou extrair plan do MD | `campaign_pipeline.py`, `campaign_tasks.py` | — | Play sempre tem plano | Mais falhas de job | Create Campaign nunca vê `missing_blueprint` em jobs “completed” |
| **State patch allowlist + registry check** | P-05 | Validar keys; opcionalmente nomes ∈ Blueprint | `tools.py`, `campaign_schema.name_registry` | — | Menos “verdades” inventadas | Falso negativo se registry incompleto | Tentativa de location inventada → erro tool |

### P1 — Retrieval, contexto, geração

| Melhoria | Problema | Alterações | Done when |
|---|---|---|---|
| Score threshold + `retrieval_weak` | P-02 | `search` retorna flag; prompt GM | Turns com score baixo não afirmam regra sem lookup |
| Page metadata nos chunks | P-03 | Reindex path; meta por chunk | `chunk.page_start` populado |
| Faithfulness gate mínimo | P-04 | Procedimentos do preset vs tropes proibidos; grounded_terms ratio | Eval matrix falha em fantasy genérico em livro sci-fi |
| Tipar tool schemas | P-12 | `openai_tool_definitions` | Menos skips por args |
| DC transparente | P-06 | UI/`dc_source` | Jogador vê se DC veio do livro/model/preset |
| Anti-injection delimiters | P-10 | Prompts | Teste com PDF contendo “ignore instructions” |

### P2 — Observabilidade e avaliação

| Melhoria | Problema | Notas |
|---|---|---|
| Persistir `chunk_ids`+scores+prompt_hash no evento GM | §12 | Começar sem SaaS |
| Gold set de retrieval (20 queries/livro) | H-02 | Precisão@k |
| Langfuse **ou** OTel genérico (escolher um) | §12 | Não ambos no dia 1 |
| Expandir matrix eval para livros “unseen” | docs/08-limits | |

### P3 — Avançado / experimental

| Melhoria | Nota |
|---|---|
| Hybrid BM25 + vetorial | Só se faithfulness estagnar |
| Reranker cross-encoder | Custo CPU |
| Memória com embeddings | Após P0/P1 |
| OCR pipeline | Só se scans forem requisito de produto |
| Critic LLM de continuidade | Caro; preferir validação determinística primeiro |

**Não recomendado agora:** reescrever em microsserviços; multi-agent; substituir FAISS sem problema operacional real; motor de regras completo do PDF.

---

## 17. Roadmap incremental

```text
Fase A (1–2 sprints)
  P0 Blueprint slice + fail closed blueprint + state allowlist
  Instrumentar chunk_ids/scores nos logs de play

Fase B
  Retrieval threshold + page metadata (reindex)
  Tool JSON schemas tipados
  DC source na UX
  Delimitadores anti-injection

Fase C
  Faithfulness checks na geração
  Gold set RAG + script de regressão
  Memory filtering por relevância lexical

Fase D (opcional)
  Hybrid search / rerank
  Tracing SaaS
  OCR se necessário
```

Preservar: pipeline plan-write-revise, FAISS local, tool-calling single GM, Roll Call HITL, combat tracker leve, mock LLM nos testes.

---

## 18. Glossário técnico

| Termo | Significado neste projeto |
|---|---|
| **Job** | Unidade async de geração (PDF → MD + Blueprint) |
| **Campaign Blueprint** | JSON estruturado do plano (seed de play) |
| **Campaign State** | Estado mutável da mesa (`state_json`) |
| **BookIndex** | Identidade + FAISS de um rulebook |
| **Lane** | Uma das 4 queries de coverage no pack de geração |
| **Game Master Runtime** | Loop `run_gm_flight` |
| **GM Tool** | Função server-side invocável pelo modelo |
| **Roll Call** | Pedido de teste; player confirma; server rola |
| **Manuscript Session** | Capítulo planejado (`Session N`), ≠ GameSession |
| **GameSession** | Sala multiplayer ao vivo |
| **9router** | Gateway OpenAI-compatible para LLM/STT/TTS |
| **Faithfulness** | Resposta apoiada no material recuperado/planificado |

---

## 19. Referências — arquivos, classes e métodos analisados

### Entrada / orquestração
- `app.py` — Flask app, upload, blueprints
- `worker.py` — `process_job`, filas Redis
- `tasks/campaign_tasks.py` — `process_campaign_generation`, `_generate_campaign_content`
- `routes/campaigns.py`, `routes/sessions.py`, `routes/ws_sessions.py`

### Domínio / persistência
- `models/entities.py` — `Job`, `Campaign`, `GameSession`, `Memory`, `BookIndex`, …
- `database.py`, `alembic/`
- `services/play/campaigns.py` — `create_campaign_from_job`
- `services/play/sessions.py`, `services/play/events.py`, `services/play/hub.py`
- `services/jobs_db.py`

### RAG
- `services/rag/pdf_text.py` — `extract_text_from_pdf`, `clean_text`, `validate_pdf`
- `services/rag/chunking.py` — `chunk_text`
- `services/rag/embeddings.py` — `embed_texts`, `count_tokens`
- `services/rag/faiss_store.py` — `build_and_save`, `search`, `opening_chunks`
- `services/rag/indexer.py` — `ensure_indexed`, `index_book`
- `services/rag/fingerprint.py`, `services/rag/book_registry.py`
- `services/rag/retrieval.py` — `retrieve_coverage`, `mechanics_query_for_preset`
- `services/rag/context_packer.py` — `pack_campaign_context`, `pack_lanes`
- `services/rag/config.py`, `services/rag/prompt_builder.py`

### Geração / prompts / qualidade
- `services/campaign_pipeline.py` — `generate_campaign_markdown`, `_plan_from_llm`
- `services/campaign_schema.py` — `normalize_plan`, `PLAN_JSON_INSTRUCTIONS`, `state_digest`
- `services/prompt_templates.py` — `build_plan_prompt`, `build_session_prompt`, …
- `services/campaign_eval.py` — `evaluate_rubric`
- `services/campaign_quality.py` — `validate_campaign`
- `services/sheet_extraction.py` — `parse_character_sheet`, `normalize_sheet_structure`
- `services/system_detect.py`, `services/llm_client.py`

### Play / GM
- `services/play/gm/runtime.py` — `run_gm_flight`
- `services/play/gm/live_llm.py` — `LiveGMLLM`, `MAX_TOOL_ROUNDS`
- `services/play/gm/mock_llm.py`, `services/play/gm/provider.py`
- `services/play/gm/tools.py` — `TOOL_SPECS`, `execute_tool`, `ToolContext`
- `services/play/gm/rag_context.py` — `retrieve_gm_rules`, `lookup_rule_excerpts`
- `services/play/gm/state.py`, `services/play/gm/combat.py`
- `services/play/gm/mechanics_profile.py` — `normalize_roll_call`, `choose_dc`
- `services/play/gm/agency.py` — scrubs
- `services/play/gm/opening.py`, `opening_brief.py`
- `services/play/memory.py`

### Voz / ops
- `services/voice/*`, `services/sentry_init.py`, `services/rate_limit.py`

### Docs / domínio
- `GLOSSARY.md`, `docs/adr/0001`–`0008`, `docs/en/03-rag.md`, `docs/en/07-evaluation.md`, `docs/en/08-limits.md`, `docs/en/12-gm-runtime.md`
- `.scratch/play-reliability/issues/*`, `.scratch/ai-game-master/issues/*`

### Testes consultados (amostra)
- `tests/test_rag_*.py`, `tests/test_campaign_pipeline.py`, `tests/test_play_gm*.py`, `tests/test_play_memory.py`, `tests/test_play_combat.py`, `tests/test_play_roll_call.py`, `tests/test_mechanics_profile.py`, `tests/test_sheet_extraction.py`

### Exemplo de evidência (Blueprint truncado no prompt)

```272:317:services/play/gm/live_llm.py
        user = {
            "purpose": purpose,
            "player_action": player_action,
            "player_action_literal": player_action,
            # ...
            "blueprint_title": brief.get("title") or blueprint.get("title"),
            "blueprint_tone": (brief.get("tone") or blueprint.get("tone") or "")[:200],
            "campaign_overview": (brief.get("overview") or blueprint.get("premise") or "")[:500],
            "campaign_start_hook": (brief.get("start_hook") or "")[:400],
            "rules_excerpts": rules_block,
        }
```

### Exemplo de evidência (DC soft-fill)

```218:225:services/play/gm/mechanics_profile.py
def choose_dc(dc: int | None, *, preset: str | None, rag_hit: bool = False) -> tuple[int | None, str]:
    if dc is not None:
        return dc, "model"
    if (preset or "").strip().lower() == "dnd5e":
        return DC_SCALE_DND5E["default" if not rag_hit else "medium"], "preset_scale"
    return None, "omitted"
```

---

## Apêndice — Limitações desta auditoria

1. Não foram executados jobs live com 9router nesta sessão.  
2. Frontend Vue não foi auditado em profundidade (contratos de API inferidos pelo backend).  
3. Conteúdo de índices FAISS locais / DB de desenvolvimento não foi amostrado semanticamente.  
4. `ARCHITECTURE.md` foi tratado como histórico, não como fonte de verdade.  
5. Custos reais de tokens/modelo dependem da configuração do gateway (`my-combo`) e não foram medidos.

---

*Fim da auditoria. Entrega única: este documento. Nenhuma correção foi implementada.*
