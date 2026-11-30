# 03: Typed retrieval + Retrieval Weak signal

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Retrieval returns a typed outcome: results, original scores, **Chunk Provenance** when known, decision config, and **Retrieval Weak** with a reason (`no_index`, `empty`, `stub_scores`; `below_floor` only if a floor is configured). Default heuristic (Q41): weak on no index / empty / stub-only hits; real scored hits with no configured floor are not-weak, but scores are always available for callers/telemetry. Keep FAISS; no magic gospel threshold (ADR 0012).

**Blocked by:** 01 — Chunk Provenance on new indexes

**Status:** resolved

- [x] Retrieval results expose scores and provenance when present
- [x] `retrieval_weak` + reason for no_index / empty / stub_scores
- [x] Optional floor hook exists but is not required / not treated as calibrated truth
- [x] Telemetry records score/weak signals safely (no secret/sheet dumps)
- [x] FAISS remains the store; no hybrid/reranker/new VDB
- [x] Acceptance proven at the typed-retrieval seam

## Answer

`retrieve_typed` returns a typed FAISS outcome: original inner-product scores, **Chunk Provenance** (`page_start` / `page_end` when the chunk has them, otherwise null — never guessed), and the decision config (`top_k`, `score_floor`, `floor_configured`, `floor_calibrated`). **Retrieval Weak** reasons, in order, are `no_index`, `empty`, and `stub_scores` (every hit score is 0.0). `below_floor` applies only when `RAG_SCORE_FLOOR` is a finite number and every score is strictly under it. A real score with no configured floor is not weak, and `floor_calibrated` stays false (ADR 0012). Search and opening chunks also pass page fields through, so generation still uses the same FAISS index. Telemetry logs the weak flag, reason, score summary, chunk ids, page ranges, and optional category; it does not log chunk text or the query. GM prompt behavior and lore query templates are unchanged.

Acceptance is `tests/test_rag_typed_retrieval.py`.

Commit: `607bb24ab0b995dc8a4f48d6810012fc16c073ed`
Merged integrate tip `e235b5ee03939bc926415d0d40d38376b010e3f2` as `aa610c3f8dd5951e41e7ca2ef21cb7a7bbf76adb`.
