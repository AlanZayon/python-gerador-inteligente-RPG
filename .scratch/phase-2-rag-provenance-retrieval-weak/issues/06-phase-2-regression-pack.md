# 06: Phase 2 regression pack

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Close Phase 2 acceptance: focused runs on indexing/chunking, typed retrieval, and play/`lookup_rules` seams demonstrate provenance, **Retrieval Weak**, grounded GM behavior, and lore vs mechanics queries. Update `docs/ai/baseline.md` so R-04 moves to covered (and R-03 improves). Phase 1 regressions (Brief, registry, patches, Job fail-closed, combat, Roll Call) stay green. No Phase 3–6 scope.

**Blocked by:** 01 — Chunk Provenance on new indexes; 02 — Legacy-tolerant index read + explicit reindex; 03 — Typed retrieval + Retrieval Weak signal; 04 — GM / lookup_rules respects Retrieval Weak; 05 — Deterministic lore vs mechanics queries

**Status:** ready-for-agent

- [ ] Indexing seam tests cover new provenance + legacy tolerance
- [ ] Retrieval seam tests cover scores, weak reasons, and telemetry hooks
- [ ] Play/`lookup_rules` seam tests cover weak non-assertion and query-intent paths
- [ ] Baseline matrix updated (R-04 covered; R-03 improved)
- [ ] Relevant Phase 1 regressions still pass
- [ ] No out-of-scope Phase 3–6 work under “regression”
