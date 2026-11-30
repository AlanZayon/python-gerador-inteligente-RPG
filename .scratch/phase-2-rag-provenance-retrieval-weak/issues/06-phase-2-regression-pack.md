# 06: Phase 2 regression pack

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Close Phase 2 acceptance: focused runs on indexing/chunking, typed retrieval, and play/`lookup_rules` seams demonstrate provenance, **Retrieval Weak**, grounded GM behavior, and lore vs mechanics queries. Update `docs/ai/baseline.md` so R-04 moves to covered (and R-03 improves). Phase 1 regressions (Brief, registry, patches, Job fail-closed, combat, Roll Call) stay green. No Phase 3–6 scope.

**Blocked by:** 01 — Chunk Provenance on new indexes; 02 — Legacy-tolerant index read + explicit reindex; 03 — Typed retrieval + Retrieval Weak signal; 04 — GM / lookup_rules respects Retrieval Weak; 05 — Deterministic lore vs mechanics queries

**Status:** resolved

- [x] Indexing seam tests cover new provenance + legacy tolerance
- [x] Retrieval seam tests cover scores, weak reasons, and telemetry hooks
- [x] Play/`lookup_rules` seam tests cover weak non-assertion and query-intent paths
- [x] Baseline matrix updated (R-04 covered; R-03 improved)
- [x] Relevant Phase 1 regressions still pass
- [x] No out-of-scope Phase 3–6 work under “regression”

## Answer

No new product tests. Tickets 01–05 already cover the seams. This pass re-ran them and updated `docs/ai/baseline.md`.

Seams: indexing provenance and legacy tolerance (`test_rag_chunking.py`, `test_rag_indexer.py`, `test_rag_legacy_index.py`); typed retrieval with scores, weak reasons, and telemetry (`test_rag_typed_retrieval.py`); play / `lookup_rules` weak non-assertion (`test_play_gm_retrieval_weak.py`); deterministic lore vs mechanics query intent (`test_play_query_intent.py`). Phase 1 Brief, registry, patches, DC origin, Job fail-closed, combat, and Roll Call stayed green.

Pytest (`python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`): focused pack **155 passed, 1 failed** (~95s). The failure is `test_gm_turn_logs_correlation_without_secrets` (`assert 'gm_turn' in ''`) when `test_play_hardening.py` runs after other play tests; the same test alone **passed**. Full suite **352 passed, 1 skipped** (~121s). The skip is the opt-in ElevenLabs test. The flake also passes in the default full-suite order. Assertion left unchanged.

Baseline: R-04 **covered**. R-03 stays **partial** and is marked improved (intent templates plus typed scores and Chunk Provenance; still no gold set). Phase 2 acceptance and residual risks are recorded in `docs/ai/baseline.md`.

Residuals: the narration filter only drops book-citing sentences (`_BOOK_FACT_SENTENCE`); a bare rule such as "The climb DC is 18." is published. A real FAISS score with no floor is not Retrieval Weak, so an off-topic neighbor can look like support. Intent markers are a closed English/Portuguese list. Generation packing has no weak gate. Legacy indexes keep unknown pages until an explicit force reindex. R-10 and R-11 stay gaps. No Phase 3–6 work.

Commit: `f9bca6b1118fcb89e263f6b912388c04fb7d79f7` Record Phase 2 acceptance: R-04 covered, R-03 improved.
Integrate tip `a4127d6ef55efdb6527f40b31d9aa693a9ca750a` was already contained; merge was already up to date.
