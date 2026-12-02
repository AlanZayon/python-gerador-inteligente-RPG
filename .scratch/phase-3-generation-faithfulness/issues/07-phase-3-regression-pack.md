# 07: Phase 3 regression pack

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** A focused regression pack proving Phase 3 did not reopen Phase 1–2 contracts: **Job** completed still requires a valid **Campaign Blueprint** (fail-closed); Retrieval Weak / Chunk Provenance play path remains intact; plan→write→revise happy path with Mock/`llm_fn` stubs still succeeds when content is aligned and valid. No frontend required. No weakening of Phase 1–2 suites to get green.

**Blocked by:** 01 — Prompt grounding contract + document delimiters; 02 — Normalize without silent narrative padding; 03 — Local plan domain validation; 04 — Post-revise Blueprint↔manuscript revalidation; 05 — Layered eval dimensions + hard gates; 06 — Adversarial injection tests

**Status:** resolved

- [x] Job Blueprint fail-closed (Phase 1) still holds
- [x] Retrieval Weak / Chunk Provenance play path (Phase 2) still holds
- [x] Aligned plan→write→revise happy path succeeds with stubs
- [x] Phase 1–2 suites are not weakened to pass
- [x] Acceptance proven as a Phase 3 regression pack runnable in CI with stubs

## Answer

`tests/test_phase3_regression_pack.py` is the Phase 3 regression pack. Stubs only. CI already collects it via `pytest -q`. Focused command: `python -m pytest tests/test_phase3_regression_pack.py -q` (4 passed).

- A manuscript-only **Job** fails closed (`missing_blueprint`); a historical completed row without a **Campaign Blueprint** is not rewritten and still cannot seed a Campaign.
- Play withholds an unbacked book rule when Retrieval Weak is the missing index, and a supported `lookup_rules` keeps Chunk Provenance (`page_start` / `page_end`).
- An aligned plan→write→revise run with an `llm_fn` stub completes the Job and creates a Campaign.

Phase 1–2 modules were not edited. A combined run of this pack plus `test_job_blueprint_completion.py`, `test_play_gm_retrieval_weak.py`, `test_rag_chunking.py`, `test_rag_typed_retrieval.py`, `test_campaign_pipeline.py`, and `test_adversarial_injection.py` was **56 passed, 2 failed**. The failures are the existing caplog order flake in `test_rag_typed_retrieval.py` (`retrieval.typed` / `reason=no_index` empty after play tests). Those two tests alone **passed**. Assertions were not weakened. Baseline R-11 is **covered**.

Re-ran on the integrate merge: `python -m pytest tests/test_phase3_regression_pack.py -q` — 4 passed.

Ticket commit: `9adf45d7429521dcf4fce86d1975da449003020f`
Ticket tip: `9adf45d7429521dcf4fce86d1975da449003020f`
Merge commit: `01ceec91b245a3abcc0b4469b9a38fc0db55bbcd`
