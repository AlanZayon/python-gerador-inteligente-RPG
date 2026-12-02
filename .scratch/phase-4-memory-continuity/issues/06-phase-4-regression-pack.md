# 06: Phase 4 regression pack

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** A focused regression pack proving Phase 4 did not reopen Phases 1–3: **Job** Blueprint fail-closed, Retrieval Weak / Chunk Provenance play path, generation faithfulness contracts, and Entity Registry mutation gates remain intact. Memory R-10 progress is visible via the Phase 4 seams without weakening older suites. Deterministic stubs only.

**Blocked by:** 01 — Ranked Memory Brief selection; 02 — write_memory Memory Kind + dedup; 03 — Reject Memory Entry on Blueprint conflict; 04 — Scopes, privacy, and leak tests; 05 — Opening + player path use ranked Memory Brief

**Status:** resolved

- [x] Job Blueprint fail-closed (Phase 1) still holds
- [x] Retrieval Weak / Chunk Provenance play path (Phase 2) still holds
- [x] Phase 3 faithfulness / injection contracts are not weakened
- [x] Entity Registry authority on world patches still holds
- [x] Phase 4 memory seams remain green alongside the pack
- [x] Acceptance proven as a Phase 4 regression pack runnable in CI with stubs

## Answer

`tests/test_phase4_regression_pack.py` is the Phase 4 regression pack. Stubs only. CI already collects it via `pytest -q`. Focused command: `python -m pytest tests/test_phase4_regression_pack.py -q` (12 passed).

- A manuscript-only Job fails closed (`missing_blueprint`); a historical completed row without a Campaign Blueprint is not rewritten and still cannot seed a Campaign.
- Play withholds an unbacked book rule when Retrieval Weak is the missing index, and a supported `lookup_rules` keeps Chunk Provenance (`chunk_id`, `page_start`, `page_end`).
- A revise that drops a planned entity still fails the Job (`blueprint_contradiction`); an aligned plan→write→revise stub completes; a hostile tool envelope is not published.
- An unknown location patch is rejected and Campaign State stays; a planned location patch persists.
- An older relevant Memory Entry outranks recent noise. A Registry denial is not stored. Session opening ranks the GM Memory Brief. Another player's turn omits Character-private knowledge while the GM brief still has it.

No Phase 4 product behavior was added in this pack. Baseline R-10 is **covered**. Re-ran on the integrate merge: `python -m pytest tests/test_phase4_regression_pack.py -q` — 12 passed.

Ticket commit: `ad949fae5294dc936f57f75fb4ab4403da7c1474`
Ticket tip: `ad949fae5294dc936f57f75fb4ab4403da7c1474`
Merge commit: `69886b99dbc51c436e67d4bb272b101c9317cc07`
