# 04: Retrieval Gold Set + CI metrics

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** A **Retrieval Gold Set** of labeled fixture queries (mechanics, lore, entities, missing-answer) against a test **BookIndex**, with pytest metrics for Precision@k, empty/no-evidence rate, and false-positive oriented checks. No live gateway or large pinned PDFs required for CI. Live reference-campaign matrix remains optional/legacy.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Gold fixtures cover mechanics, lore, entity, and missing-answer cases
- [x] Precision@k (or equivalent) is measured in pytest against fixtures
- [x] Empty / no-evidence cases are asserted
- [x] False-positive oriented checks exist for off-topic hits where labeled
- [x] CI path needs no live LLM/gateway
- [x] Acceptance proven at the Retrieval Gold Set seam

## Answer

The Retrieval Gold Set scores labeled fixture queries for mechanics, lore, entity, and missing-answer against a synthetic BookIndex. Chunk and query vectors are fixture coordinates, so CI measures Precision@k, empty rate, no-evidence rate, and false-positive rate without a live embedder or gateway. `tests/test_retrieval_gold_set.py`: 11 passed.

Ticket commit: `1d451e1f4a6f5c1fe64a50b1ea9cc0c337dd9d81`
Merge commit: `73c9e9c0d71955f506e8a523053297dd225667c8`
