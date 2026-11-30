# 01: Chunk Provenance on new indexes

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Newly built **BookIndex** chunks retain **Chunk Provenance**: `page_start` / `page_end` from extract→clean→chunk (spanning chunks store a range). Cleaning must not destroy page association. Never invent page numbers without evidence. Index metadata records a chunk-pipeline/schema version. Verified at the indexing/chunking seam.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Single-page text retains correct page range on chunks
- [ ] Cross-page chunks store a page interval, not a guessed single page
- [ ] Cleaning preserves page association for indexing
- [ ] No invented provenance without evidence
- [ ] Chunk-pipeline/schema version is recorded in index metadata
- [ ] Acceptance proven at the indexing/chunking seam
