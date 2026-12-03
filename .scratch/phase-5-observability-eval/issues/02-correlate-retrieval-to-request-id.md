# 02: Correlate retrieval telemetry to request_id

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Retrieval telemetry (chunk ids, scores, page ranges / **Chunk Provenance**, **Retrieval Weak** + reason) joins the same `request_id` as the turn’s **Turn Trace**, so investigators can see what evidence grounded that turn. No chunk text or query dumps in the safe allowlist. Does not change Retrieval Weak play policy beyond correlation/metadata.

**Blocked by:** 01 — Turn Trace for play/opening

**Status:** ready-for-agent

- [ ] Retrieval telemetry carries the turn `request_id`
- [ ] Chunk ids, scores, and page ranges when known appear on the correlated trace
- [ ] Retrieval Weak flag/reason is joinable to the same request_id
- [ ] Chunk text and raw query are not added to the safe allowlist
- [ ] Retrieval Weak play behavior is otherwise unchanged
- [ ] Acceptance proven at the retrieval↔turn correlation seam with stubs
