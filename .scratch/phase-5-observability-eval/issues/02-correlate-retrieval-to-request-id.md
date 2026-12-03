# 02: Correlate retrieval telemetry to request_id

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Retrieval telemetry (chunk ids, scores, page ranges / **Chunk Provenance**, **Retrieval Weak** + reason) joins the same `request_id` as the turn’s **Turn Trace**, so investigators can see what evidence grounded that turn. No chunk text or query dumps in the safe allowlist. Does not change Retrieval Weak play policy beyond correlation/metadata.

**Blocked by:** 01 — Turn Trace for play/opening

**Status:** resolved

- [x] Retrieval telemetry carries the turn `request_id`
- [x] Chunk ids, scores, and page ranges when known appear on the correlated trace
- [x] Retrieval Weak flag/reason is joinable to the same request_id
- [x] Chunk text and raw query are not added to the safe allowlist
- [x] Retrieval Weak play behavior is otherwise unchanged
- [x] Acceptance proven at the retrieval↔turn correlation seam with stubs

## Answer

Retrieval telemetry joins the same `request_id` as the Turn Trace. `project_retrieval_correlation` records chunk ids, scores, page ranges, and each retrieval's Retrieval Weak flag and reason for the opening search and for `lookup_rules`, while the top-level flag stays the turn's existing Retrieval Weak decision. `retrieval.typed` logs carry that request_id. Chunk text and the raw query stay off the allowlist, and Retrieval Weak play policy is otherwise unchanged. `tests/test_retrieval_correlation.py` and `tests/test_turn_trace.py`: 6 passed.

Ticket commit: `08042be233927c7d4536e42915eeada8d61e7ace`
Merge commit: `6271ff3b5e525b1a81f27fec573d94a00c3e6cc6`
