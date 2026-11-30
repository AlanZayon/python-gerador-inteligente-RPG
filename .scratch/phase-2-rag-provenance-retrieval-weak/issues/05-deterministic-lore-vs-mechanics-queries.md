# 05: Deterministic lore vs mechanics queries

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Play-side query construction uses deterministic templates/heuristics by intent (rules/mechanics, lore/setting, entity, procedure)—no LLM query expansion. Lore-oriented asks no longer collapse to mechanics-only query shapes. Observable via query string and/or tagged retrieval telemetry at the retrieval/play seams. Generation lane packing may inherit page metadata but is not the acceptance focus.

**Blocked by:** 03 — Typed retrieval + Retrieval Weak signal

**Status:** ready-for-agent

- [ ] Intent categories exist for mechanics, lore, entity, and procedure
- [ ] Query construction is deterministic (no LLM expansion)
- [ ] Lore-oriented asks produce a distinct, non-mechanics-only query path
- [ ] Behavior is verifiable at retrieval and/or play seams
- [ ] No Phase 3 faithfulness gate sneaks in under “query”
