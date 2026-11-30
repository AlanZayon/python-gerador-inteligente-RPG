# 03: Typed retrieval + Retrieval Weak signal

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Retrieval returns a typed outcome: results, original scores, **Chunk Provenance** when known, decision config, and **Retrieval Weak** with a reason (`no_index`, `empty`, `stub_scores`; `below_floor` only if a floor is configured). Default heuristic (Q41): weak on no index / empty / stub-only hits; real scored hits with no configured floor are not-weak, but scores are always available for callers/telemetry. Keep FAISS; no magic gospel threshold (ADR 0012).

**Blocked by:** 01 — Chunk Provenance on new indexes

**Status:** ready-for-agent

- [ ] Retrieval results expose scores and provenance when present
- [ ] `retrieval_weak` + reason for no_index / empty / stub_scores
- [ ] Optional floor hook exists but is not required / not treated as calibrated truth
- [ ] Telemetry records score/weak signals safely (no secret/sheet dumps)
- [ ] FAISS remains the store; no hybrid/reranker/new VDB
- [ ] Acceptance proven at the typed-retrieval seam
