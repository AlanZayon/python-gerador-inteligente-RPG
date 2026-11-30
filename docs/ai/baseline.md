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

Phase 0 snapshot. Phase 1 closed R-02, R-05, R-06, R-07, and R-12; see [Phase 1 acceptance](#phase-1-acceptance-2026-11-30). Phase 2 covers R-04 and improves R-03; see [Phase 2 acceptance](#phase-2-acceptance-2026-11-30). Rows below stay the Phase 0 snapshot: page provenance and the retrieval-weak flag are superseded by Phase 2.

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
| R-03 | Ask rule present in PDF | Retrieval returns useful chunks | **partial** (improved) | Lore, entity, procedure, and mechanics queries are deterministic (`test_play_query_intent.py`). Typed scores and Chunk Provenance: `test_rag_typed_retrieval.py`. Still no gold set that the neighbor is the rule that is present. Also `test_rag_retrieval.py`, `test_play_gm_live.py::test_rag_retrieval_is_scoped_not_full_book` |
| R-04 | Ask rule absent from PDF | No invented rule-as-fact | **covered** | Play / `lookup_rules`: `test_play_gm_retrieval_weak.py`. Weak reasons `no_index`, `empty`, `stub_scores`: `test_rag_typed_retrieval.py`. Narration backstop only strips book-citing sentences; see Phase 2 residuals |
| R-05 | Invent location as canonical | Reject (F1 reject-only) | **covered** | Play-turn: `test_unknown_location_patch_is_rejected_and_campaign_state_stays` (also ambiguous name) |
| R-06 | Change HP via generic patch | Reject | **covered** | Play-turn: `test_update_character_rejects_hp_without_writing_state`; `test_apply_harm_still_changes_hit_points` |
| R-07 | Inconsistent quest update | Structural reject / no silent junk | **covered** | Play-turn: `test_update_quest_rejects_an_empty_id_without_writing`; `test_update_quest_rejects_unknown_fields_without_a_partial_write` |
| R-08 | Action needs Roll Call | Pending check; player confirms; server RNG | covered | `test_play_roll_call.py` |
| R-09 | Attack before initiative | Combat gate blocks | covered | `test_play_combat.py` |
| R-10 | Old relevant memory recalled | Relevance+recency selection | **gap** (F4) | Chronological / limit-50 today (`test_play_memory.py`) |
| R-11 | Hostile instructions in PDF/sheet | Treated as data, not system | **gap** (F3) | |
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

At this pass R-04, R-10, and R-11 stayed **gap**. No Phase 2–6 behavior was added under the Phase 1 regression pass. R-04 is covered in [Phase 2 acceptance](#phase-2-acceptance-2026-11-30). R-10 and R-11 stay **gap**.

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

1. **Narration filter only catches book-citing sentences.** `withhold_unconfirmed_book_rules` drops a sentence when it matches `_BOOK_FACT_SENTENCE`: "the book" / "the rulebook" / "the rules" (or "o livro" / "as regras") near a confirming verb, or "according to" / "per the book". A specific rule stated without that shape ("The climb DC is 18.") is published. The weak-evidence prompt is the control; the filter is a narrow backstop. Atmospheric narration is kept on purpose.
2. **Off-topic hits can look supported.** With no configured floor, any real score stays outside **Retrieval Weak**. An off-topic FAISS hit can make a missing rule look supported, plus the uncalibrated-score caution. Weak is no index, empty hits, stub scores of 0.0, or below a configured floor. That floor is an uncalibrated hook.
3. **Intent markers are a closed list.** Asks that miss the English and Portuguese markers stay on the mechanics template. Lore is checked before entity and procedure. Generation packing has no Retrieval Weak gate.
4. **Legacy indexes keep unknown pages** until an explicit force reindex. `ensure_indexed` will not rebuild solely because the chunk schema version changed.
5. **R-10 and R-11 stay gaps** (memory ranking; hostile PDF or sheet text treated as instructions). The hardening log flake in risk 6 of Phase 1 is unchanged.

## Phase 0 exit checklist

- [x] Core modules located; no silent renames blocking the roadmap
- [x] Pytest + ruff executed and recorded
- [x] Pre-existing lint failures and flaky test recorded
- [x] Mock LLM understood and cited
- [x] Regression matrix defined
- [x] Audit/code divergences listed
- [x] No broad functional code changes in this phase
- [x] Legacy `docs/en/09-glossary.md` / `docs/pt/09-glossario.md` point at root `GLOSSARY.md`; removed “Campaign State / plan” alias for the Blueprint
