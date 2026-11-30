# 02: Legacy-tolerant index read + explicit reindex

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Indexes built before provenance still load: missing pages mean unknown, never guessed. Operators get a clear warning when page metadata is absent. Rebuilding for provenance requires an explicit force/reindex path; routine ensure-indexed flows do **not** rebuild solely because the schema version bumped. Short operator documentation of how to reindex is part of done (ADR 0013).

**Blocked by:** 01 — Chunk Provenance on new indexes

**Status:** resolved

- [x] Legacy chunks without page fields load without error
- [x] Missing provenance is treated as unknown (not fabricated)
- [x] Warning/telemetry when pages are absent on an index in use
- [x] Explicit force/reindex rebuilds with provenance; default ensure path does not auto-wipe/rebuild on version bump alone
- [x] Operator-facing reindex steps are documented
- [x] Acceptance proven at the indexing/load seam

## Answer

Legacy **BookIndex** files still load. Chunks that omit `page_start` / `page_end` come back as unknown (`null`); the loader does not guess a page and does not rewrite `chunks.json`. The first use of that index in a process logs a warning that pages are unknown and that recording them takes an explicit force reindex. `ensure_indexed` and `index_book` reuse the on-disk index when `chunk_schema_version` is missing or behind; only `force=True` rebuilds, and that rebuild writes real page ranges. Operator steps are in `docs/pt/03-rag.md` and `docs/en/03-rag.md`; `scripts/index_book.py --force` says the same. Retrieval Weak, GM behavior, and query templates are unchanged.

Commit: `3fa7d5cc0647eb0c7a1f553a55baea0539f52b1c`
