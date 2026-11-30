# 02: Legacy-tolerant index read + explicit reindex

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Indexes built before provenance still load: missing pages mean unknown, never guessed. Operators get a clear warning when page metadata is absent. Rebuilding for provenance requires an explicit force/reindex path; routine ensure-indexed flows do **not** rebuild solely because the schema version bumped. Short operator documentation of how to reindex is part of done (ADR 0013).

**Blocked by:** 01 — Chunk Provenance on new indexes

**Status:** ready-for-agent

- [ ] Legacy chunks without page fields load without error
- [ ] Missing provenance is treated as unknown (not fabricated)
- [ ] Warning/telemetry when pages are absent on an index in use
- [ ] Explicit force/reindex rebuilds with provenance; default ensure path does not auto-wipe/rebuild on version bump alone
- [ ] Operator-facing reindex steps are documented
- [ ] Acceptance proven at the indexing/load seam
