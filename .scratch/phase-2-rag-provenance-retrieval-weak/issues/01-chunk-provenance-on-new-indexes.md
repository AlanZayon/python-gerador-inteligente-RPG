# 01: Chunk Provenance on new indexes

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Newly built **BookIndex** chunks retain **Chunk Provenance**: `page_start` / `page_end` from extract→clean→chunk (spanning chunks store a range). Cleaning must not destroy page association. Never invent page numbers without evidence. Index metadata records a chunk-pipeline/schema version. Verified at the indexing/chunking seam.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Single-page text retains correct page range on chunks
- [x] Cross-page chunks store a page interval, not a guessed single page
- [x] Cleaning preserves page association for indexing
- [x] No invented provenance without evidence
- [x] Chunk-pipeline/schema version is recorded in index metadata
- [x] Acceptance proven at the indexing/chunking seam

## Answer

New **BookIndex** builds keep **Chunk Provenance**. `clean_text` still drops `--- Página N ---` markers and repeated headers, and the same clean now keeps a page id per surviving character. `chunk_extracted_text` writes `page_start` / `page_end` from those ids: one page stays a single-page range, a chunk that contains several pages stores the min–max interval, and text with no marker stays `null` rather than a guessed page. `ensure_indexed` passes the extracted text through so pre-cleaning cannot drop that map. `save_index` records `chunk_schema_version` `1` on `meta.json`. Legacy reindex policy, Retrieval Weak, and query templates are unchanged.

Commit: `dc8dbb45316e3cd136fb32febeae7706ec2cceae`
