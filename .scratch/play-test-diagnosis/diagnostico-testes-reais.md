# Diagnóstico — falhas observadas em testes reais de play

**Data:** 2026-11-18  
**Escopo:** backend `python-gerador-inteligente-RPG` + frontend de mesa `pdf-translate-vue` (Lobby / play)  
**Método:** rastreio de código, prompts do GM Runtime, tools, ADRs e testes automatizados (não é reexecução da mesa).

## Resumo executivo

Quase todos os sintomas batem em três padrões estruturais:

1. **Autoridade mecânica diluída no LLM** — skill, atributo, DC, modificador e intenção da ação são escolhidos/interpretados pelo modelo, com pouca validação server-side.
2. **Tracker de combate leve + prompt “PC vs NPC”** — o servidor não modela PvP; `begin_combat` sempre embute o grupo como `party`.
3. **Voz e UI acopladas ao fim do flight** — TTS só depois de LLM + tools + commit; no browser, autoplay e payloads grandes atrasam ou silenciam o áudio.

| # | Sintoma (teste real) | Veredito | Severidade |
|---|---|---|---|
| 1 | Confusão Inteligência ↔ Sabedoria (e outras skills) | Bug de produto / lacuna de validação | Alta |
| 2 | DC quase sempre 15 | Comportamento do LLM (não há default 15 no código) | Média |
| 3 | Narração cita “resultado 17…” | Comportamento atual **incentivado** por prompt/teste | Média (imersão) |
| 4 | Ação entendida errado (cadeira) | Lacuna de grounding de intenção | Alta |
| 5 | Fichas interpretadas errado | Extração fraca + sheet truncada / memórias fora do prompt | Alta |
| 6 | Combate / PvP / duplicação / CD na iniciativa | Lacunas do tracker + prompt + gates | Crítica |
| 7 | UI mobile ruim | Layout de lobby/play não otimizado para touch | Média |
| 8 | Voz atrasada / muda em produção | Pipeline sequencial + autoplay + base64 | Alta |

---

## 1. Confusão Inteligência × Sabedoria (e risco em outras rolagens)

### O que foi observado

Na hora da rolagem, o GM pediu / resolveu com o atributo errado (ex.: Inteligência no lugar de Sabedoria). A expectativa é que o mesmo tipo de erro apareça em outras skills (Força/Destreza, Carisma/Intimidação, etc.).

### Diagnóstico

Não existe, no servidor, um mapa canônico **skill → atributo → modificador da ficha**.

Fluxo real:

```text
ação do player
  → LiveGMLLM escolhe skill + notation + dc
  → tool request_roll grava pending_check
  → Player confirma
  → DiceRng resolve
```

Evidências:

- `request_roll` aceita qualquer string em `skill` e qualquer `notation` (`services/play/gm/tools.py`). Não valida contra o BookIndex nem contra a ficha.
- O system prompt instrui o modelo a “name the skill, the dice notation, and the DC” e dá o exemplo correto `Sabedoria (Percepção)`, mas **não** impõe tabela de atributos (`services/play/gm/live_llm.py`).
- `lookup_rules` / RAG devolve trechos livres do livro; a interpretação continua no LLM (`services/play/gm/rag_context.py`).
- A ficha no prompt live chega como blob truncado (`abilities` ≤ 400 chars, `raw_excerpt` ≤ 500), sem JSON estruturado de mods — ver §5.

### Causa raiz

**Ambiguidade do LLM sem guardrail mecânico.** O erro INT/SAB é o sintoma mais visível de um pipeline em que a “regra” vive só no texto do modelo.

### Direção de correção

- Após `lookup_rules`, validar / normalizar skill contra um vocabulário do preset (ex. D&D 5e: Percepção → Sabedoria).
- Derivar `notation` dos mods da ficha estruturada, não do chute do modelo.
- Se o modelo pedir skill ambígua, forçar `alternatives` ou corrigir server-side antes de emitir o Roll Call.

---

## 2. DC constantemente 15 — default do código ou da IA?

### O que foi observado

Os DCs vinham quase sempre 15; só mudavam quando o pedido era “muito acima da média”.

### Diagnóstico

**Não há DC padrão 15 hardcoded no backend.**

- Em `request_roll`, `dc` é opcional: `_optional_int(args.get("dc"))` — se o modelo não passar, fica `null` (`tools.py`).
- O mock de testes usa **DC 12**, não 15 (`mock_llm.py`).
- Busca no repositório por `DC 15` / `dc = 15` como default de check: **não encontrada**.

O valor 15 vem do **viés estatístico do LLM** (em D&D 5e, CD 15 ≈ dificuldade média) quando:

1. o RAG não devolve uma tabela de dificuldades clara, ou  
2. o modelo não consulta / não aplica o trecho, ou  
3. a ação parece “média” no senso comum.

Isso casa com o teste real: só pedidos extremos empurram o modelo para 18–20+.

### Causa raiz

DC é **escolhido pela IA** no tool call, sem escala obrigatória ligada ao BookIndex (fácil / médio / difícil / quase impossível).

### Direção de correção

- Prompt + tool: exigir `lookup_rules` com query de dificuldade **antes** de `request_roll`, e citar o trecho usado.
- Escala server-side por preset (ex. 10/15/20) com override só quando o RAG indicar outro valor.
- Telemetria: logar `(skill, dc, reason, rag_hit)` para medir distribuição real de DCs.

---

## 3. Narração expõe o número da rolagem (“resultado de 17…”)

### O que foi observado

Frases do tipo *“Com o resultado de 17 em seu teste de Percepção”* na narração pública — quebra imersão.

### Diagnóstico

Isso **não é só alucinação acidental**; o sistema atual **alimenta e até espera** números na fala.

Evidências:

- No purpose `roll_resolution`, o prompt diz “Narrate success or failure” mas **não proíbe** citar o total; `resolved_roll` (com `total`, `dc`, `success`) vai no JSON do user (`live_llm.py`).
- `campaign_state.last_dice` também é reinjetado em turnos seguintes.
- O teste `test_target_confirms_roll_clears_pending_and_narrates` **afirma** `"17" in result["narration"]` (`tests/test_play_roll_call.py`).
- O mock narra explicitamente: `The {skill} check settles on {total}.`
- Na UI, além da narração, há linha mecânica `Last dice: … total … DC …` (`LobbyPage.vue`).

Separar dois canais:

| Canal | Hoje | Ideal para imersão |
|---|---|---|
| Roll Call (pedido) | Fala skill + dado + CD (proposital, ADR 0007) | OK na mesa / UI de confirmação |
| Resolução (resultado) | Narração cita o número | Narração diegética; número só no painel de dados |
| UI `last_dice` | Sempre visível | Manter como HUD mecânico |

### Causa raiz

Produto trata o total como conteúdo narrativo legítimo; falta política “números no HUD, prosa no mundo”.

### Direção de correção

- Prompt de `roll_resolution`: proibir citar total/DC/rolls; narrar só o efeito no mundo.
- Atualizar testes que exigem o número na narração.
- Manter o breakdown mecânico só em `last_dice` / eventos `check_result`.

---

## 4. Entendendo ações erradas (ex.: jogar cadeira → subir e gritar)

### O que foi observado

Player: *“eu pego a cadeira e jogo no meio da sala”*.  
GM: trata como subir na cadeira e gritar alto. Em falha, isso “parece” consequência — mas a intenção foi trocada.

### Diagnóstico

A ação entra como **texto livre** (`submit_player_action` → `player_action` no contexto). Não há:

- parser de intenção (verbo + objeto + alvo),
- confirmação de interpretação (“você está tentando X?”),
- constraint de que a falha preserve a ação declarada.

`scrub_unsolicited_pc_actions` (`agency.py`) só impede o GM de inventar atos **voluntários de outros PCs**. Não corrige má leitura da ação do ator.

Sobre “é aceitável porque o teste falhou?”:

- **Aceitável:** falhou em *arremessar* a cadeira (escorrega, acerta a parede, faz barulho, atrai atenção).
- **Não aceitável:** a falha **reescreve** a ação para outra (subir + gritar) que o player não declarou.

O segundo caso é falha de grounding, não “falha dramática boa”.

### Causa raiz

LLM como único intérprete de intenção + liberdade total na narração de falha, sem amarração à declaração do player.

### Direção de correção

- Prompt: “A falha distorce o resultado da ação declarada; nunca substitua a ação por outra.”
- Opcional: passo estruturado `{intent, approach, risk}` antes de tools.
- Em combate / objetos, heurísticas já existem para *não* virar combate ao atacar mesa/porta (`combat.py` `_NON_COMBAT_TARGET_RE`); falta equivalente para grounding narrativo.

---

## 5. Interpretando as fichas errado

### O que foi observado

O GM usa informações erradas das fichas (mods, skills, equipamentos, quem é quem).

### Diagnóstico — cadeia frágil em três elos

**Elo A — Extração (geração)**  
`services/sheet_extraction.py` pede JSON solto: `name, class, level, abilities, equipment, backstory, raw_excerpt`.  
`abilities` e `equipment` são strings livres; PDF OCR/texto ruim → parse LLM inventa ou mistura campos. Sem schema de atributos/skills/mods numéricos.

**Elo B — O que o GM live realmente vê**  
`runtime._sheet_brief` e `live_llm._build_messages` enviam só:

- `class`, `level`
- `abilities` truncado a 400
- `raw_excerpt` truncado a 500

**`equipment` é descartado** no prompt live. O party só envia `[{"name": ...}]` — sem ficha dos aliados.

**Elo C — Memórias calculadas e não injetadas**  
`run_gm_flight` monta `memories_gm` / `memories_player` no `context`, mas `LiveGMLLM._build_messages` **não inclui** essas chaves no JSON enviado ao modelo. Continuam úteis só para scrub de narração privada e resposta HTTP — o LLM “não lembra” o que `write_memory` gravou.

Resultado: o modelo **chuta** `1d20+N`, inventa proficiências e confunde personagem A com B quando os nomes/trechos se parecem.

### Causa raiz

Ficha não é uma fonte estruturada de verdade no runtime; é um resumo textual curto e incompleto.

### Direção de correção

- Schema de ficha tipado por `system_preset` (attrs, skills, AC, HP, ataques).
- Injetar sheet completa do ator + resumo dos outros PCs.
- Passar `memories_gm` (resumidas) para o prompt live.
- Fazer `notation`/`modifier` saírem de lookup determinístico na ficha, com o LLM só escolhendo *qual* check.

---

## 6. Combate quebrado (PvP, duplicação, narração, CD na iniciativa)

### O que foi observado

- Dois PCs lutando entre si → um personagem duplicado.
- Respostas de luta falhando.
- Não narra bem combate entre players.
- Puxava CD/DC na iniciativa sem necessidade.

### Diagnóstico por subproblema

#### 6.1 Arquitetura (contexto)

ADR 0008 / `combat.py`: combate é **tracker leve**, não motor de regras. Procedimentos vêm do livro via LLM. Gates server-side:

- ataque/dano sem encounter → `combat_required`
- ataque sem iniciativa do combatente → `initiative_required`
- ação fora do turno (com iniciativas prontas) → `not_your_turn`

Isso estabiliza “PC vs NPC initiative-first”, mas **não modela PvP**.

#### 6.2 Duplicação de personagem

`_tool_begin_combat` **sempre** adiciona todos os PCs claimed da sessão com `side="party"`. Depois acrescenta a lista `npcs` do LLM.

Se, num PvP, o modelo também passar um PC em `npcs` (como oponente), o mesmo nome/personagem aparece **duas vezes** (uma como `pc`/`party`, outra como `npc`/`opposition`).  
`find_combatant` resolve por `id`, `character_id` **ou nome** — lookups por nome ficam ambíguos com duplicatas.

Não há teste de PvP; `test_begin_combat_creates_pcs_and_npcs` só cobre party + NPC hostil.

#### 6.3 Lados e narração PvP

Todos os PCs nascem `side="party"`. O prompt assume oposição NPC (`begin_combat naming the hostile NPCs`).  
`update_combatant` *pode* mudar `side`, mas o modelo raramente faz isso de forma consistente.  
Resultado: tracker “acha” que ambos são aliados; a prosa inventa turnos / alvos / clones.

#### 6.4 Respostas falhando / não narra o confronto

Causas sobrepostas:

1. **Turn gate** — o segundo PC age fora da vez → HTTP 409 `not_your_turn` (UI já trata).
2. **Fila + Roll Call** — enquanto há `pending_check`, ações de qualquer um bloqueiam (`awaiting_roll`).
3. **Timeouts** — axios default 120s; voz 300s; flight inclui até 3 rounds de tools + narrate + TTS (`campaignApi.js`, `MAX_TOOL_ROUNDS = 3`). Em produção a UI mostra “O GM demorou demais”.
4. **Fallback de LLM** — se o provider falha, narração genérica “The weave flickers…” (`runtime.py`).
5. **Gates de combate** — modelo tenta ataque cedo; recebe erro; precisa de outro round; às vezes narra mal o handoff.

“Não narra acontecimento no combate entre os próprios players” = combinação de prompt NPC-cêntrico + turnos/Roll Calls engasgando o beat narrativo.

#### 6.5 CD na iniciativa

- Iniciativa é detectada por keyword (`looks_like_initiative_roll`) e **não** passa pelo gate de ataque.
- Mas `request_roll` ainda aceita `dc` opcional. Nada no servidor **zera** DC quando a skill/reason é iniciativa.
- O prompt manda “name … the DC” para *todo* Roll Call → o modelo aplica CD 15 também na iniciativa (onde, em D&D, normalmente só importa o total comparado entre combatentes).

### Causa raiz

Tracker party-vs-NPC + confiança total no LLM para popular oponentes/lados/DC; PvP é caminho não desenhado.

### Direção de correção

- Modo PvP: ao detectar violência PC→PC, `begin_combat` sem duplicar; marcar lados (`opposition` / `duel`) via `character_id`.
- Rejeitar `npcs` cujo nome bata com PC claimed.
- Server: se `looks_like_initiative_roll`, forçar `dc=null`.
- Prompt: “Initiative has no DC; compare totals.”
- Política de narração PvP explícita + testes de regressão.

---

## 7. Melhorar UI do celular

### O que foi observado

Experiência ruim no mobile durante a mesa.

### Diagnóstico

A mesa vive em `pdf-translate-vue/src/pages/LobbyPage.vue`: **lobby + play + combate + roll call + voz + live events** numa única coluna `max-w-3xl`, cards empilhados, muito scroll.

Pontos concretos:

- Header esconde links (`hidden md:inline` / `hidden sm:…`) — ok, mas a página de play não tem chrome mobile próprio.
- Ação, Roll Call, combate e “Live events” competem pelo mesmo viewport; no telefone o histórico some acima da dobra.
- **Hold to speak** usa `pointerdown` / `pointerup` / `pointerleave` — em mobile, `pointerleave` ao arrastar o dedo cancela cedo; não há botão tap-to-toggle.
- Mistura PT/EN na UI de play (“Submit action”, “Roll Call”, “Rolar”, “Narrar em voz alta”).
- Painel de combate com HP/side é legível, mas não sticky; ao digitar a ação o contexto de turno some.
- Não há layout “só mesa” (fullscreen play) separado do lobby administrativo (invite, roster, homolog seats).

### Causa raiz

UI de mesa nasceu desktop/lobby; mobile é adaptação Tailwind parcial, não um fluxo touch-first.

### Direção de correção

- Separar Lobby vs Play (rotas ou modos).
- Play mobile: narração sticky no topo, input + mic fixos no rodapé, combate colapsável.
- Mic: press-and-hold *ou* tap to toggle; evitar cancel por `pointerleave`.
- Tipografia/botões maiores; menos cards aninhados; i18n consistente.

---

## 8. Voz não sai “na hora” em produção (Vercel / deploy)

### O que foi observado

Com o app em produção (ex. frontend na Vercel), a voz atrasa ou não acompanha a narração.

### Diagnóstico — latência estrutural + falhas de entrega

Pipeline atual (ADR 0006 + `runtime.py`):

```text
LLM (+ até 3 rounds de tools)
  → narrate_after_tools (às vezes)
  → persiste estado + publica eventos WS
  → só então synthesize_table_audio (ElevenLabs)
  → publica gm_audio (base64) + devolve audio no HTTP
```

Consequências:

1. **A voz sempre espera o GM inteiro.** Não há streaming TTS (`eleven_v3` sem WS realtime — ADR 0006).
2. **Payload enorme:** áudio vai como `data_base64` no WebSocket e na resposta HTTP. Comentário explícito no frontend: *“Funnel/WS often drops large gm_audio payloads”* — por isso `playResponseAudioIfNeeded` prioriza o HTTP.
3. **Autoplay:** `Audio.play()` falha com `NotAllowedError` sem gesto do usuário → mensagem pedindo “Narrar em voz alta”. Em mobile/produção isso é frequente se a aba não teve interação recente.
4. **Rede produção:** frontend Vercel → API remota; timeout axios 120s (ação) / 300s (voz). O usuário vê texto (ou timeout) **antes** ou **sem** áudio se o TTS estourar / falhar (TTS é best-effort e não reverte estado).
5. Dedup por prefixo do base64 pode impedir replay legítimo em edge cases (`lastPlayedAudioKey`).

### Causa raiz

Áudio é pós-processamento síncrono do flight + transporte base64 frágil + política de autoplay do browser — não um “bug só da Vercel”, mas a Vercel/produção **amplifica** latência e falhas de autoplay/rede.

### Direção de correção

- Publicar `gm_narration` imediatamente; TTS em background com evento `gm_audio` depois (já quase é o modelo mental do ADR; falta UX de “texto agora / voz em seguida”).
- Servir áudio por URL curta (R2/S3/presigned) em vez de base64 no WS.
- Streaming HTTP TTS quando o provider permitir.
- Unlock de áudio no primeiro tap (“Ativar voz”) na sessão.
- Métricas: `llm_ms`, `tts_ms`, `audio_bytes`, `play_error`.

---

## Mapa causa → sintoma

```text
                    ┌─ skill/attr errados ──────────┐
Ficha fraca +       ├─ DC “sempre 15” ──────────────┤
LLM sem guardrail ──┼─ ação reescrita ──────────────┼→ mesa “burra”
                    ├─ mods inventados ─────────────┤
                    └─ números na prosa ────────────┘

begin_combat party-all + npcs livres ──→ duplicata / PvP quebrado
gates + fila + timeout ────────────────→ “luta não responde”
request_roll + DC opcional na init ────→ CD indevida na iniciativa

LLM+tools+TTS síncrono + base64 + autoplay ──→ voz atrasada/muda em prod
LobbyPage desktop-first ─────────────────────→ mobile ruim
```

## Priorização sugerida (se for atacar em seguida)

1. **P0** Combate PvP / anti-duplicação / DC null na iniciativa  
2. **P0** Grounding de ação + proibir número na narração de resolução  
3. **P1** Ficha estruturada + injetar memórias no prompt live + mods determinísticos  
4. **P1** Escala de DC ligada a RAG/preset (acabar com o “sempre 15”)  
5. **P1** Voz: unlock + URL de áudio + TTS fora do caminho crítico do HTTP  
6. **P2** UI play mobile (input sticky, mic toggle, separar lobby)

## Referências de código

| Área | Onde |
|---|---|
| Roll Call / DC | `services/play/gm/tools.py`, ADR 0007, `docs/pt/13-roll-call.md` |
| Prompt GM | `services/play/gm/live_llm.py` |
| Runtime / TTS seam | `services/play/gm/runtime.py`, `voice_out.py`, ADR 0006 |
| Combate | `services/play/gm/combat.py`, ADR 0008, `docs/pt/14-combat.md` |
| Fichas | `services/sheet_extraction.py`, `_sheet_brief` em `runtime.py` |
| Agência | `services/play/gm/agency.py` |
| UI mesa | `pdf-translate-vue/src/pages/LobbyPage.vue` |
| API client | `pdf-translate-vue/src/services/campaignApi.js` |

---

## Comentários

- Diagnóstico baseado em leitura de código e testes existentes; não substitui um log de sessão real (`tool_results`, `observability.latency_ms`, payloads de `request_roll`).
- Se quiser o próximo passo: transformar cada linha da priorização em issues `.scratch/.../issues/NN-*.md` com status `ready-for-agent`.
