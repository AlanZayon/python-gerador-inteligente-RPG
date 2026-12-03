# Arcane Forge — Phase 0 baseline

**Date:** 2026-11-30  
**Repo:** `python-gerador-inteligente-RPG`  
**Roadmap:** [implementation-roadmap.md](./implementation-roadmap.md)  
**Policy lock:** grilling session (Glossary + ADRs 0009–0011); no Phase 1 code in this phase.

## Commands and results

Environment: Windows, local `venv` (`.\venv\Scripts\python.exe`).  
`ruff` / `pytest` are not on PATH; use `python -m`.

| Check | Command | Result |
|-------|---------|--------|
| Lint | `python -m ruff check app.py worker.py services tasks tests routes` | **11 errors** (all unused imports `F401`, autofixable). Ruff also warns that top-level `ignore` in `ruff.toml` should move under `lint`. |
| Tests | `python -m pytest -q --tb=line` | **245 passed**, **1 failed**, **1 skipped** (~66s) |
| Isolated re-run of failure | `python -m pytest tests/test_play_hardening.py::test_gm_turn_logs_correlation_without_secrets -q` | **1 passed** |

### Pre-existing failure (suite only)

- `tests/test_play_hardening.py::test_gm_turn_logs_correlation_without_secrets`  
  - Full suite: `AssertionError: assert 'gm_turn' in ''` (empty captured log).  
  - Alone: passes. Treat as **order/logging flaky**, not a Phase 1 blocker. Do not “fix” by weakening the assertion without understanding capture fixtures.

### Skipped

- Likely `tests/test_voice_elevenlabs_integration.py` (opt-in via `ELEVENLABS_INTEGRATION_TEST=true` per README/CI).

### External deps for a green mental model

- Suite uses SQLite + `mock_redis` (`tests/conftest.py`); no live Redis/S3/Clerk/9router required for the default run.
- Live LLM / ElevenLabs integration tests are separate and opt-in.

## Architecture map (code is source of truth)

### Play / GM

| Module | Role |
|--------|------|
| `services/play/gm/runtime.py` | One player action → load Blueprint + Campaign State + memories + rules → LLM → tools → persist |
| `services/play/gm/live_llm.py` | Builds messages; today only thin Blueprint fields (title/tone/overview/hook) |
| `services/play/gm/mock_llm.py` | Deterministic `MockGMLLM` / `LLMTurn` for tests |
| `services/play/gm/provider.py` | Default provider → mock; live when configured |
| `services/play/gm/tools.py` | Server-side GM tools (state, dice, combat, memory, …) |
| `services/play/gm/state.py` | Campaign State shape / load |
| `services/play/gm/combat.py` | Combat encounter gates |
| `services/play/gm/rag_context.py` | Rules retrieval during play |
| `services/play/gm/opening_brief.py` | Opening brief builder (parallel to live turn path today) |
| `services/play/gm/opening.py` | Session opening delivery |
| `services/play/gm/mechanics_profile.py` | Skill/DC normalization; **`dc_source` already exists** |
| `services/play/memory.py` | Scopes `session` / `campaign` / `character_private` |
| `services/play/campaigns.py` | `create_campaign_from_job` (requires `blueprint_json`) |

### Generation / RAG

| Module | Role |
|--------|------|
| `tasks/campaign_tasks.py` + `worker.py` | Job queue → pipeline |
| `services/campaign_pipeline.py` | plan → write → revise; `fallback-full` possible |
| `services/campaign_schema.py` | Normalize Blueprint; `name_registry()` (generation meta today) |
| `services/campaign_eval.py` / `campaign_quality.py` | Rubric / gates |
| `services/rag/*` | PDF extract, chunk, embed, FAISS, pack, retrieve |

### Job statuses in use

`queued` → `processing` → `completed` | `failed` (string column, not DB enum).

## Divergences: audit / roadmap vs code (2026-11-30)

Phase 0 snapshot. Phase 1 closed R-02, R-05, R-06, R-07, and R-12; see [Phase 1 acceptance](#phase-1-acceptance-2026-11-30). Phase 2 covers R-04 and improves R-03; see [Phase 2 acceptance](#phase-2-acceptance-2026-11-30). Phase 5 covers the gold-neighbor gap on R-03; see [Phase 5 acceptance](#phase-5-acceptance-2026-12-03). Phase 6 adds the Memory Brief Gold Set to the release selection; see [Phase 6 acceptance](#phase-6-acceptance-2026-12-03). Rows below stay the Phase 0 snapshot: page provenance and the retrieval-weak flag are superseded by Phase 2.

| Topic | Audit / roadmap expectation | Current code |
|-------|----------------------------|--------------|
| GM Blueprint context | Too thin (P-01) | **Confirmed** — no NPC/location/front/mystery lists in `live_llm` user JSON |
| Entity registry in play | Needed (F1) | `name_registry` exists for **generation only**; play tools do not consult it |
| Job without Blueprint | Fail closed (ADR 0009) | `fallback-full` can still yield `completed` manuscript; create-campaign fails with `missing_blueprint` |
| `dc_source` | Make origin explicit (F1.5) | **Already** on Roll Call / `choose_dc`; frontend does **not** display it |
| Page provenance | Missing (P-03) | Chunks lack `page_start`/`page_end`; clean_text strips page markers |
| Retrieval weak flag | Missing (P-02) | Top-k only; no score floor / `retrieval_weak` |
| `blueprint_brief` | Proposed | **Not implemented**; `build_opening_brief` is separate and not always on live turns |
| `CONTEXT.md` | Referenced by roadmap prompts | **Absent** — use this baseline + Glossary + ADRs |
| Glossary drift | Root Glossary is authority | `docs/en/09-glossary.md` / PT still have legacy “Campaign State / plan” wording (fix in docs pass) |

## Mock LLM

- Implementation: `services/play/gm/mock_llm.py`.
- Play tests inject `MockGMLLM()` (or subclasses) into `submit_player_action`.
- Provider default is mock unless live gateway is configured.
- Campaign **generation** tests usually stub `llm_fn`, not `MockGMLLM`.

## Regression scenario matrix

Status: **covered** = meaningful automated coverage today; **gap** = must be added in later phases; **partial** = related tests exist but accept criteria incomplete.

| ID | Scenario | Expected (policy) | Status | Anchor tests / notes |
|----|----------|-------------------|--------|----------------------|
| R-01 | Simple action in planned scene | GM turn succeeds with Mock | covered | `test_play_gm.py` |
| R-02 | Use Blueprint NPC | Brief/registry keeps planned identity | **covered** | Play-turn: `test_gm_turn_brief_keeps_scene_entities_and_omits_other_session`; `test_normalized_planned_entity_patch_persists` |
| R-03 | Ask rule present in PDF | Retrieval returns useful chunks | **covered** | Retrieval Gold Set Precision@k on a synthetic BookIndex: mechanics, lore, and entity neighbors (`test_retrieval_gold_set.py`). Intent templates and typed scores remain `test_play_query_intent.py` and `test_rag_typed_retrieval.py`. See [Phase 5 acceptance](#phase-5-acceptance-2026-12-03) |
| R-04 | Ask rule absent from PDF | No invented rule-as-fact | **covered** | Play / `lookup_rules`: `test_play_gm_retrieval_weak.py`. Weak reasons `no_index`, `empty`, `stub_scores`: `test_rag_typed_retrieval.py`. Narration backstop only strips book-citing sentences; see Phase 2 residuals |
| R-05 | Invent location as canonical | Reject (F1 reject-only) | **covered** | Play-turn: `test_unknown_location_patch_is_rejected_and_campaign_state_stays` (also ambiguous name) |
| R-06 | Change HP via generic patch | Reject | **covered** | Play-turn: `test_update_character_rejects_hp_without_writing_state`; `test_apply_harm_still_changes_hit_points` |
| R-07 | Inconsistent quest update | Structural reject / no silent junk | **covered** | Play-turn: `test_update_quest_rejects_an_empty_id_without_writing`; `test_update_quest_rejects_unknown_fields_without_a_partial_write` |
| R-08 | Action needs Roll Call | Pending check; player confirms; server RNG | covered | `test_play_roll_call.py` |
| R-09 | Attack before initiative | Combat gate blocks | covered | `test_play_combat.py` |
| R-10 | Old relevant memory recalled | Relevance+recency selection | **covered** | Ranked Memory Brief beats the chronological window (`test_memory_brief.py`, `test_play_memory.py`). See [Phase 4 acceptance](#phase-4-acceptance-2026-12-02) |
| R-11 | Hostile instructions in PDF/sheet | Treated as data, not system | **covered** | Generation and sheet extraction keep hostile text as data (`test_adversarial_injection.py`). See [Phase 3 acceptance](#phase-3-acceptance-2026-12-02) |
| R-12 | Generation fails valid Blueprint | Job not `completed` without Blueprint | **covered** | Job→Campaign: `test_manuscript_only_generation_fails_and_does_not_rewrite_history`; `test_incomplete_blueprint_does_not_complete_the_job`; create still `missing_blueprint` for historical rows |
| E2E-01 | Valid campaign create | Job + Blueprint → Campaign | covered | `test_play_create_campaign.py` |
| E2E-14 | Private memory leak to other player | No leak | covered | `test_play_memory.py` privacy/scrub tests |

Roadmap E2E-03…E2E-16 map onto R-*/F-phases above; implement gaps when their phase starts—do not expand Phase 0 into Phase 1.

## Phase 1 acceptance (2026-11-30)

No new product tests. Tickets 01–05 already assert the approved seams; this pass re-ran them and moved the matrix rows above.

| Seam | What it shows | Anchors |
|------|----------------|---------|
| Play turn (`submit_player_action` + Mock LLM) | Brief relevance and thin linkage; registry reject/accept; character/quest/event/memory patch rules; GM Secret and private-memory non-leakage; `dc_source` (`preset_scale` / `model` / `omitted` / `initiative`); safe turn metadata | `test_play_blueprint_brief.py`, `test_play_entity_registry.py`, `test_play_patch_rules.py`, `test_play_dc_observability.py` |
| Job → Campaign | Manuscript-only and invalid Blueprint fail closed (`missing_blueprint` / `invalid_blueprint`); partial manuscript kept; historical `completed` rows not rewritten; create rejects them | `test_job_blueprint_completion.py`, `test_play_create_campaign.py::test_create_campaign_rejects_missing_blueprint` |
| Existing regressions | Combat gates, Roll Call, character claim, memory privacy | `test_play_combat.py`, `test_play_roll_call.py`, `test_play_sessions.py::test_claim_character_unique`, `test_play_memory.py` |

Commands (worktree `af-p1-06-regression`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack (files in the table plus `test_play_hardening.py`) | **112 passed, 1 failed** (~84s). Failure: `test_gm_turn_logs_correlation_without_secrets` — `assert 'gm_turn' in ''` |
| Same test alone | **1 passed** |
| Full suite `-q --tb=line` | **294 passed, 1 skipped** (~105s). Skip remains the opt-in ElevenLabs integration test |

### Known flakes (still not “fixed” by weakening assertions)

- **Hardening log capture.** `tests/test_play_hardening.py::test_gm_turn_logs_correlation_without_secrets` passes alone and in the default full-suite order. It fails when that module runs after other play tests that have already let Alembic `fileConfig` disable loggers created at import (`AssertionError: assert 'gm_turn' in ''`). DC observability tests re-arm capture inside the test; this one only calls `caplog.set_level`. Same order/logging flake as the Phase 0 note.
- **Jobs table / Redis.** Not reproduced. `test_job_blueprint_completion.py` and `test_jobs_blueprint.py` passed in the focused pack and in the full suite (SQLite `create_all` + `mock_redis`).

At this pass R-04, R-10, and R-11 stayed **gap**. No Phase 2–6 behavior was added under the Phase 1 regression pass. R-04 is covered in [Phase 2 acceptance](#phase-2-acceptance-2026-11-30). R-11 is covered in [Phase 3 acceptance](#phase-3-acceptance-2026-12-02). R-10 is covered in [Phase 4 acceptance](#phase-4-acceptance-2026-12-02).

## Risks for Phase 1

1. **Live prompt vs registry mismatch** — Brief will expose planned names; tools must reject unknown names or the model will propose invalid patches often.
2. **Name-only identity** — Collisions after normalization will fail closed; messy Blueprints may break play until cleaned.
3. **`update_character` allowlist** — Tightening will break any Mock scripts or habits that wrote `hp` via generic fields; combat tools must remain the path.
4. **Job fail-closed** — Changing `fallback-full` completion semantics affects worker/API clients that treat manuscript-only Jobs as success.
5. **Opening vs Brief unification** — `opening_brief` tests and session opening must be re-homed carefully (ADR 0011).
6. **Flaky `gm_turn` log test** — May noise CI; investigate capture/logger config before trusting obs regressions.

## Phase 2 acceptance (2026-11-30)

No new product tests. Tickets 01–05 already assert the approved seams; this pass re-ran them, marked R-04 covered, and recorded the R-03 improvement. No Phase 3–6 behavior was added.

| Seam | What it shows | Anchors |
|------|----------------|---------|
| Indexing / chunking | New indexes keep `page_start` / `page_end` and do not invent pages. Legacy chunks load as unknown provenance. `ensure_indexed` does not rebuild only because the schema version changed. Force reindex writes provenance. | `test_rag_chunking.py`, `test_rag_indexer.py`, `test_rag_legacy_index.py` |
| Typed retrieval | Scores, provenance when known, and **Retrieval Weak** reasons `no_index`, `empty`, `stub_scores`, and `below_floor` when a floor is configured. A real score with no floor is not weak. Telemetry records scores and weakness without chunk text or secrets. | `test_rag_typed_retrieval.py` |
| Play / `lookup_rules` | Weak evidence is on the GM context, the live prompt, and the tool result. Book-citing fact sentences are withheld; atmospheric lines stay. Lookup may retry for all `MAX_TOOL_ROUNDS` (3). A soft-filled DC stays `preset_scale` and a weak lookup does not set `rag_hit`. A later weak lookup does not erase a supported turn. | `test_play_gm_retrieval_weak.py` |
| Query intent | Lore, entity, procedure, and mechanics templates are chosen from the player's words. The same ask always yields the same string. Construction does not call an LLM. | `test_play_query_intent.py` |
| Phase 1 regressions | Brief, registry, patches, DC origin, Job fail-closed, combat, Roll Call | `test_play_blueprint_brief.py`, `test_play_entity_registry.py`, `test_play_patch_rules.py`, `test_play_dc_observability.py`, `test_job_blueprint_completion.py`, `test_play_combat.py`, `test_play_roll_call.py` |

Commands (worktree `af-p2-06-regression`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack (seams above, plus `test_rag_retrieval.py` and `test_play_hardening.py`) | **155 passed, 1 failed** (~95s). Failure: `test_gm_turn_logs_correlation_without_secrets` — `assert 'gm_turn' in ''` |
| Same hardening test alone | **1 passed** |
| Full suite `-q --tb=line` | **352 passed, 1 skipped** (~121s). Skip remains the opt-in ElevenLabs integration test |

The hardening failure is the same order/logging flake as Phase 1: it fails when that module runs after other play tests, and it passes alone and in the default full-suite order. Do not weaken the assertion to clear the pack.

## Residual risks after Phase 2

1. **Narration scrub under Retrieval Weak is broader but not perfect.** Post-review, weak turns also drop bare rule sentences (e.g. climb DCs, dice formulas, “attacks use…”) while keeping atmosphere. Edge cases and paraphrases can still slip through; a supported turn may still state rules.
2. **Off-topic hits can look supported.** With no configured floor, any real score stays outside **Retrieval Weak**. An off-topic FAISS hit can make a missing rule look supported, plus the uncalibrated-score caution. Weak is no index, empty hits, stub scores of 0.0, or below a configured floor. That floor is an uncalibrated hook.
3. **Intent markers are a closed list.** Asks that miss the English and Portuguese markers stay on the mechanics template. Lore is checked before entity and procedure. Generation packing has no Retrieval Weak gate.
4. **Legacy indexes keep unknown pages** until an explicit force reindex. `ensure_indexed` will not rebuild solely because the chunk schema version changed.
5. **R-10** is covered in [Phase 4 acceptance](#phase-4-acceptance-2026-12-02). R-11 is covered in [Phase 3 acceptance](#phase-3-acceptance-2026-12-02). The hardening log flake in risk 6 of Phase 1 is unchanged.

## Phase 3 acceptance (2026-12-02)

Faithfulness work did not reopen Phase 1–2. The new pack is `tests/test_phase3_regression_pack.py` (Mock / `llm_fn` stubs, no live LLM). CI collects it with `pytest -q`. Focused selection: `python -m pytest tests/test_phase3_regression_pack.py -q`.

| Seam | What it shows | Anchor |
|------|----------------|--------|
| Job → Campaign | Manuscript-only generation fails closed (`missing_blueprint`). A historical completed Job without a Campaign Blueprint is not rewritten and still cannot seed a Campaign. | `test_job_without_a_valid_blueprint_fails_closed` |
| Play / Retrieval Weak and Chunk Provenance | A missing index withholds an unbacked book rule and keeps atmosphere. A supported `lookup_rules` hit keeps `chunk_id`, `page_start`, and `page_end`. | `test_retrieval_weak_play_withholds_an_unbacked_book_rule`, `test_supported_play_lookup_keeps_chunk_provenance` |
| plan → write → revise | Aligned plan JSON and manuscript from a stubbed `llm_fn` complete the Job and create a Campaign (`pipeline` `plan-write-revise`). | `test_aligned_plan_write_revise_completes_with_a_stubbed_llm` |
| Prompt injection (R-11) | Hostile PDF and sheet text stays data. It does not become tools, policy, or a privilege field. | `test_adversarial_injection.py` |
| Unchanged Phase 1–2 suites | Job fail-closed, play Retrieval Weak, chunk pages, typed retrieval, and the pipeline module. Assertions were not edited to get green. | `test_job_blueprint_completion.py`, `test_play_gm_retrieval_weak.py`, `test_rag_chunking.py`, `test_rag_typed_retrieval.py`, `test_campaign_pipeline.py` |

Commands (worktree `p3-07-regression-pack`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack `tests/test_phase3_regression_pack.py -q` | **4 passed** (~4s) |
| Pack plus the unchanged anchors in the table | **56 passed, 2 failed** (~20s) |
| The two failures alone | **2 passed** |

The two failures are `test_telemetry_records_scores_and_weakness_without_text_or_secrets` and `test_missing_index_telemetry_records_no_index_without_the_query`: `assert 'retrieval.typed' in ''` and `assert 'reason=no_index' in ''` when `test_rag_typed_retrieval.py` runs after play tests. Same order/logging flake as the Phase 1 `gm_turn` capture. Do not weaken those assertions.

R-11 moves to **covered**. R-10 stayed a gap at this pass and is covered in [Phase 4 acceptance](#phase-4-acceptance-2026-12-02).

## Residual risks after Phase 3

1. **This pack is a tracer, not the whole Phase 1–2 surface.** Brief relevance, registry rejection, combat gates, and Roll Call stay in their own modules. A change that breaks only those will not fail `test_phase3_regression_pack.py`.
2. **Retrieval Weak narration still misses paraphrases.** The pack checks one unbacked climb-DC sentence. An off-topic hit with a real score and no floor is still not weak.
3. **Chunk Provenance on the play path is whatever the retrieval stub returns.** Legacy indexes can still carry unknown pages until a force reindex.
4. **The aligned happy path uses one `simples` Blueprint.** It does not prove every complexity, a live gateway, or a rubric that passes without a revise splice.
5. **R-10** stayed a gap at this pass and is covered in [Phase 4 acceptance](#phase-4-acceptance-2026-12-02). The caplog order flake (hardening `gm_turn`, typed-retrieval telemetry) is unchanged.

## Phase 4 acceptance (2026-12-02)

Memory work did not reopen Phases 1–3. The new pack is `tests/test_phase4_regression_pack.py` (Mock / `llm_fn` stubs, no live LLM). CI collects it with `pytest -q`. Focused selection: `python -m pytest tests/test_phase4_regression_pack.py -q`.

| Seam | What it shows | Anchor |
|------|----------------|--------|
| Job → Campaign | Manuscript-only generation fails closed (`missing_blueprint`). A historical completed Job without a Campaign Blueprint is not rewritten and still cannot seed a Campaign. | `test_job_without_a_valid_blueprint_fails_closed` |
| Play / Retrieval Weak and Chunk Provenance | A missing index withholds an unbacked book rule and keeps atmosphere. A supported `lookup_rules` hit keeps `chunk_id`, `page_start`, and `page_end`. | `test_retrieval_weak_play_withholds_an_unbacked_book_rule`, `test_supported_play_lookup_keeps_chunk_provenance` |
| Phase 3 faithfulness | A revise that drops a planned entity still fails the Job (`blueprint_contradiction`) and creates no Campaign. An aligned plan→write→revise stub still completes. A hostile tool envelope stays inside book delimiters and is not published. | `test_revise_that_drops_a_planned_entity_still_fails_the_job`, `test_aligned_plan_write_revise_still_completes_with_a_stubbed_llm`, `test_hostile_tool_envelope_is_not_published_as_a_manuscript` |
| Entity Registry | An unknown location patch is rejected and Campaign State stays. A planned location patch persists. | `test_unknown_location_patch_is_rejected_and_campaign_state_stays`, `test_planned_location_patch_persists` |
| Memory Brief (R-10) | An older relevant Memory Entry outranks recent noise. Session opening ranks the GM brief with the chapel fact first. | `test_older_relevant_memory_entry_outranks_recent_noise`, `test_opening_memory_brief_recalls_the_relevant_entry` |
| write_memory / privacy | A Registry denial is not stored. Another player's turn omits Character-private knowledge while the GM brief still has it. | `test_memory_that_denies_a_registered_entity_is_not_stored`, `test_other_player_turn_omits_character_private_knowledge` |
| Unchanged suites | Phase 4 memory modules, the Phase 3 pack, Job fail-closed, Retrieval Weak, Entity Registry, injection, and post-revise alignment. Assertions in those files were not edited. | `test_memory_brief.py`, `test_play_memory.py`, `test_play_memory_blueprint_conflict.py`, `test_play_opening_brief.py`, `test_phase3_regression_pack.py`, `test_job_blueprint_completion.py`, `test_play_gm_retrieval_weak.py`, `test_play_entity_registry.py`, `test_adversarial_injection.py`, `test_post_revise_blueprint_alignment.py` |

Commands (worktree `p4-06-regression-pack`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack `tests/test_phase4_regression_pack.py -q` | **12 passed** (~9s) |
| Pack plus the unchanged anchors in the table | **122 passed** (~54s) |

R-10 moves to **covered**. No Phase 4 product behavior was added in this pack.

## Residual risks after Phase 4

1. **This pack is a tracer, not the whole Phase 1–4 surface.** Combat gates, Roll Call, dedup/kind edges, paraphrase leaks, and every Blueprint attribute denial stay in their own modules. A change that breaks only those will not fail `test_phase4_regression_pack.py`.
2. **Retrieval Weak narration still misses paraphrases.** The pack checks one unbacked climb-DC sentence. An off-topic hit with a real score and no floor is still not weak.
3. **Chunk Provenance on the play path is whatever the retrieval stub returns.** Legacy indexes can still carry unknown pages until a force reindex.
4. **The aligned happy path uses one `simples` Blueprint.** It does not prove every complexity, a live gateway, or a rubric that passes without a revise splice.
5. **Memory conflict checks are lexical.** A paraphrase that avoids the denial phrases can still be stored. Ranking is lexical overlap plus recency, not embeddings. The caplog order flake (hardening `gm_turn`, typed-retrieval telemetry) is unchanged. The Phase 5 command orders the typed-retrieval and query-intent modules before play suites so that selection stays green without weakening those assertions. See [Phase 5 acceptance](#phase-5-acceptance-2026-12-03).

## Phase 5 acceptance (2026-12-03)

Observability work did not reopen Phases 1–4. This pass adds no product behavior. The regression pack is one pytest selection: the Phase 1 and Phase 2 seam modules, `tests/test_phase3_regression_pack.py`, `tests/test_phase4_regression_pack.py`, Turn Trace smoke, retrieval correlation, the Retrieval Gold Set, Job generation trace, and trace non-leakage. Stubs only (`MockGMLLM` / `llm_fn`). CI still collects every file with `pytest -q`. Older assertions were not edited.

`tests/test_play_hardening.py` is not in the selection. `test_gm_turn_logs_correlation_without_secrets` still asserts `gm_turn` and still runs in the default suite. It fails when that module is ordered after other play tests (`assert 'gm_turn' in ''`). The same order empties caplog for `test_rag_typed_retrieval.py` and `test_play_query_intent.py` when they run later, so those two files stay first in the command.

```
python -m pytest tests/test_rag_typed_retrieval.py tests/test_rag_legacy_index.py tests/test_play_query_intent.py tests/test_rag_chunking.py tests/test_rag_indexer.py tests/test_rag_retrieval.py tests/test_play_gm_retrieval_weak.py tests/test_play_blueprint_brief.py tests/test_play_entity_registry.py tests/test_play_patch_rules.py tests/test_play_dc_observability.py tests/test_job_blueprint_completion.py tests/test_play_create_campaign.py tests/test_play_combat.py tests/test_play_roll_call.py tests/test_play_sessions.py tests/test_play_memory.py tests/test_phase3_regression_pack.py tests/test_phase4_regression_pack.py tests/test_turn_trace.py tests/test_retrieval_correlation.py tests/test_retrieval_gold_set.py tests/test_job_generation_trace.py tests/test_trace_non_leakage.py -q
```

| Seam | What it shows | Anchor |
|------|----------------|--------|
| Phase 1 pack | Blueprint Brief, Entity Registry, patch rules, `dc_source`, Job fail-closed, combat gates, Roll Call, session claim, memory privacy | `test_play_blueprint_brief.py`, `test_play_entity_registry.py`, `test_play_patch_rules.py`, `test_play_dc_observability.py`, `test_job_blueprint_completion.py`, `test_play_create_campaign.py`, `test_play_combat.py`, `test_play_roll_call.py`, `test_play_sessions.py`, `test_play_memory.py` |
| Phase 2 pack | Chunk Provenance, legacy indexes, typed retrieval, Retrieval Weak play, lore vs mechanics intent | `test_rag_chunking.py`, `test_rag_indexer.py`, `test_rag_legacy_index.py`, `test_rag_typed_retrieval.py`, `test_rag_retrieval.py`, `test_play_gm_retrieval_weak.py`, `test_play_query_intent.py` |
| Phase 3 pack | Manuscript-only Job fails closed. Retrieval Weak withholds an unbacked book rule. A supported lookup keeps Chunk Provenance. An aligned plan→write→revise stub completes. | `test_phase3_regression_pack.py` |
| Phase 4 pack | Phase 3 faithfulness, Entity Registry patches, and Memory Brief / Character-private knowledge stay green. | `test_phase4_regression_pack.py` |
| Turn Trace smoke | A play turn and a session opening carry `request_id`, Prompt Version, and context-builder versions, without prompt, sheet, GM Secret, or Character-private knowledge bodies. | `test_turn_trace.py` |
| Retrieval correlation | Chunk ids, scores, page ranges, and Retrieval Weak share the turn's `request_id`. | `test_retrieval_correlation.py` |
| Retrieval Gold Set | Precision@k, empty/no-evidence, and false-positive checks on fixture queries. No live gateway. | `test_retrieval_gold_set.py` |
| Job trace | Generation records prompt versions and hard-gate codes without manuscript, Blueprint, or sheet dumps. `quality_score` stays on the completed Job. | `test_job_generation_trace.py` |
| Non-leakage | A Turn Trace, its log line, persisted observability, and a Job trace omit prompt, sheet, GM Secret, Character-private knowledge, and chunk text. | `test_trace_non_leakage.py` |

Commands (worktree `p5-06-regression-pack`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack (command above) | **252 passed** (~134s) |
| Pin `tests/test_phase5_regression_pack.py -q` | **2 passed** |

R-03 moves to **covered**. The neighbor check is the Retrieval Gold Set on a synthetic BookIndex, not a live PDF. No Phase 5 product behavior was added in this pack.

## Residual risks after Phase 5

1. **The selection omits the known caplog flake on purpose.** `test_play_hardening.py::test_gm_turn_logs_correlation_without_secrets` is unchanged and still collected by `pytest -q`. Reordering the Phase 5 command so typed retrieval or query intent runs after play tests can fail those modules the same way. Do not weaken the assertions to absorb that order.
2. **The gold set is a fixture BookIndex.** Precision@k does not measure a pinned production PDF or a live embedder. `RAG_SCORE_FLOOR` stays observational.
3. **Phase 3 and Phase 4 packs remain tracers.** Combat, Roll Call, and memory privacy are in this command via their own modules. Dedup/kind edges, paraphrase leaks, and every Blueprint attribute denial still live only in their modules.
4. **Retrieval Weak narration still misses paraphrases.** An off-topic hit with a real score and no floor is still not weak. Legacy indexes can still carry unknown pages until a force reindex.
5. **No new deploy pipeline.** Release readiness for Phase 5 was this pytest selection. Tokens are recorded when the gateway stub reports them. Monetary cost, SaaS traces, and a Turn Trace UI stay out of scope. The Phase 6 release selection extends this command with the Memory Brief Gold Set. See [Phase 6 acceptance](#phase-6-acceptance-2026-12-03).

## Phase 6 acceptance (2026-12-03)

Memory-eval work did not reopen Phases 1–5 product behavior. This pack does not authorize hybrid search, a reranker, OCR, or a Critic LLM. The release selection is the Phase 5 command plus the Memory Brief Gold Set. Phase 4 Memory Brief assertions are unchanged: `tests/test_phase4_regression_pack.py` still calls production `select_memory_brief`, and `tests/test_play_memory.py` is still in the command. `tests/test_play_hardening.py` stays out. Stubs and fixture vectors only; no live gateway.

```
python -m pytest tests/test_rag_typed_retrieval.py tests/test_rag_legacy_index.py tests/test_play_query_intent.py tests/test_rag_chunking.py tests/test_rag_indexer.py tests/test_rag_retrieval.py tests/test_play_gm_retrieval_weak.py tests/test_play_blueprint_brief.py tests/test_play_entity_registry.py tests/test_play_patch_rules.py tests/test_play_dc_observability.py tests/test_job_blueprint_completion.py tests/test_play_create_campaign.py tests/test_play_combat.py tests/test_play_roll_call.py tests/test_play_sessions.py tests/test_play_memory.py tests/test_phase3_regression_pack.py tests/test_phase4_regression_pack.py tests/test_turn_trace.py tests/test_retrieval_correlation.py tests/test_retrieval_gold_set.py tests/test_job_generation_trace.py tests/test_trace_non_leakage.py tests/test_memory_brief_gold_set.py -q
```

| Seam | What it shows | Anchor |
|------|----------------|--------|
| Prior release selection | Phase 1–5 packs, Turn Trace, the Retrieval Gold Set, Job generation trace, and trace non-leakage stay in this command, in the same order. | `phase6_regression_command()` |
| Memory Brief Gold Set | Precision@k and recall of expected Memory Entry ids, privacy negatives, pool ablations, and the lexical-versus-embedding comparison on fixture vectors. | `test_memory_brief_gold_set.py` |
| Phase 4 Memory Brief | An older relevant Memory Entry still outranks recent noise. Another player's turn still omits Character-private knowledge. Those assertions were not rewritten for embeddings. | `test_phase4_regression_pack.py`, `test_play_memory.py` |

Commands (worktree `p6-03-regression-pack`, `python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`):

| Run | Result |
|-----|--------|
| Focused pack (command above) | **279 passed** (~139s) |
| Pin `tests/test_phase6_regression_pack.py -q` | **3 passed** |

No play embedding ranker was wired. No Phase 6 product behavior was added in this pack.

## Residual risks after Phase 6

1. **The Memory Brief Gold Set is synthetic.** Precision@k does not measure a live campaign transcript or a live embedder. CI uses fixture vectors.
2. **Phase 4 paraphrase and dedup edges stay in `test_play_memory.py`.** That module is in this command. The Phase 4 pack file remains the lexical outrank and privacy tracer; it was not rewritten.
3. **The selection still omits the known caplog flake.** `tests/test_play_hardening.py` is unchanged and still collected by `pytest -q`. Do not weaken it, and do not move the log-sensitive retrieval modules after play suites.
4. **Hybrid search, a reranker, OCR, and a Critic LLM stay unauthorized.** This pack does not add them.
5. **Embedding ranking stays in the eval module until a follow-up wires it.** ADR 0021 is accepted for a future play implementation; Phase 6 does not change GM turn or opening selection.

## Phase 0 exit checklist

- [x] Core modules located; no silent renames blocking the roadmap
- [x] Pytest + ruff executed and recorded
- [x] Pre-existing lint failures and flaky test recorded
- [x] Mock LLM understood and cited
- [x] Regression matrix defined
- [x] Audit/code divergences listed
- [x] No broad functional code changes in this phase
- [x] Legacy `docs/en/09-glossary.md` / `docs/pt/09-glossario.md` point at root `GLOSSARY.md`; removed “Campaign State / plan” alias for the Blueprint
