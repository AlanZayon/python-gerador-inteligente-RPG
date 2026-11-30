# Chunk Provenance with tolerant legacy indexes

New indexing preserves **Chunk Provenance** (`page_start` / `page_end` when page markers supply evidence; spanning chunks keep a range). On-disk FAISS indexes without page metadata remain readable: missing pages mean unknown, never guessed. Rebuilding for provenance requires an explicit force/reindex path; `ensure_indexed` does not wipe or rebuild solely because a chunk-schema version bumped. We rejected silent deletion of indexes and rejected inventing page numbers after markers were stripped.
