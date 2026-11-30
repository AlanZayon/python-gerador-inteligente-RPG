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
| R-02 | Use Blueprint NPC | Brief/registry keeps planned identity | **gap** (F1) | No Blueprint Brief yet; npc_flags free-form in `test_play_gm.py` |
| R-03 | Ask rule present in PDF | Retrieval returns useful chunks | partial | `test_rag_retrieval.py`, `test_play_gm_live.py::test_rag_retrieval_is_scoped_not_full_book` |
| R-04 | Ask rule absent from PDF | No invented rule-as-fact | **gap** (F2) | No `retrieval_weak` behavior |
| R-05 | Invent location as canonical | Reject (F1 reject-only) | **gap** (F1) | ADR 0010 |
| R-06 | Change HP via generic patch | Reject | **gap** (F1) | `apply_harm` path covered in combat; generic `update_character` still merges arbitrary fields |
| R-07 | Inconsistent quest update | Structural reject / no silent junk | **gap** (F1) | Quests are open dicts today |
| R-08 | Action needs Roll Call | Pending check; player confirms; server RNG | covered | `test_play_roll_call.py` |
| R-09 | Attack before initiative | Combat gate blocks | covered | `test_play_combat.py` |
| R-10 | Old relevant memory recalled | Relevance+recency selection | **gap** (F4) | Chronological / limit-50 today (`test_play_memory.py`) |
| R-11 | Hostile instructions in PDF/sheet | Treated as data, not system | **gap** (F3) | |
| R-12 | Generation fails valid Blueprint | Job not `completed` without Blueprint | **partial** | `fallback-full` still allowed; `test_play_create_campaign.py::…missing_blueprint` gates create |
| E2E-01 | Valid campaign create | Job + Blueprint → Campaign | covered | `test_play_create_campaign.py` |
| E2E-14 | Private memory leak to other player | No leak | covered | `test_play_memory.py` privacy/scrub tests |

Roadmap E2E-03…E2E-16 map onto R-*/F-phases above; implement gaps when their phase starts—do not expand Phase 0 into Phase 1.

## Risks for Phase 1

1. **Live prompt vs registry mismatch** — Brief will expose planned names; tools must reject unknown names or the model will propose invalid patches often.
2. **Name-only identity** — Collisions after normalization will fail closed; messy Blueprints may break play until cleaned.
3. **`update_character` allowlist** — Tightening will break any Mock scripts or habits that wrote `hp` via generic fields; combat tools must remain the path.
4. **Job fail-closed** — Changing `fallback-full` completion semantics affects worker/API clients that treat manuscript-only Jobs as success.
5. **Opening vs Brief unification** — `opening_brief` tests and session opening must be re-homed carefully (ADR 0011).
6. **Flaky `gm_turn` log test** — May noise CI; investigate capture/logger config before trusting obs regressions.

## Phase 0 exit checklist

- [x] Core modules located; no silent renames blocking the roadmap
- [x] Pytest + ruff executed and recorded
- [x] Pre-existing lint failures and flaky test recorded
- [x] Mock LLM understood and cited
- [x] Regression matrix defined
- [x] Audit/code divergences listed
- [x] No broad functional code changes in this phase
- [x] Legacy `docs/en/09-glossary.md` / `docs/pt/09-glossario.md` point at root `GLOSSARY.md`; removed “Campaign State / plan” alias for the Blueprint
