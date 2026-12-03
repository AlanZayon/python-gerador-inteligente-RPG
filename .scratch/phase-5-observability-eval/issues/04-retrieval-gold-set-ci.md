# 04: Retrieval Gold Set + CI metrics

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** A **Retrieval Gold Set** of labeled fixture queries (mechanics, lore, entities, missing-answer) against a test **BookIndex**, with pytest metrics for Precision@k, empty/no-evidence rate, and false-positive oriented checks. No live gateway or large pinned PDFs required for CI. Live reference-campaign matrix remains optional/legacy.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Gold fixtures cover mechanics, lore, entity, and missing-answer cases
- [ ] Precision@k (or equivalent) is measured in pytest against fixtures
- [ ] Empty / no-evidence cases are asserted
- [ ] False-positive oriented checks exist for off-topic hits where labeled
- [ ] CI path needs no live LLM/gateway
- [ ] Acceptance proven at the Retrieval Gold Set seam
