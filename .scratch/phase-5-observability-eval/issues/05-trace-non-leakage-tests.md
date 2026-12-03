# 05: Trace non-leakage tests

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Automated tests that fail if full prompts, sheet text, **GM Secret**, or **Character-private knowledge** content appear in Turn Trace logs, persisted observability, or Job traces. Complements allowlists—does not rely on scrub alone. Covers play/opening traces after correlation lands.

**Blocked by:** 01 — Turn Trace for play/opening; 02 — Correlate retrieval telemetry to request_id

**Status:** resolved

- [x] Tests fail if GM Secret text appears in turn observability/logs under test
- [x] Tests fail if Character-private knowledge text appears in traces under test
- [x] Tests fail if full prompt/sheet bodies appear in the safe allowlist paths
- [x] Correlated retrieval fields still do not include chunk text
- [x] Acceptance proven at the non-leakage seam with fixtures

## Answer

Play turns, session openings, and Job completion are checked with planted canaries. `tests/test_trace_non_leakage.py` fails if a GM Secret, Character-private knowledge string, full prompt, sheet body, manuscript, or retrieval chunk text appears in a Turn Trace, its log lines, persisted observability, or a Job `generation_trace`. Correlated retrieval records still carry chunk ids without chunk text or the query. The Job trace stays on prompt-version hashes, template ids, and hard-gate codes. `tests/test_trace_non_leakage.py`: 3 passed.

Ticket commit: `8dc912a7cc9fe056d229e370d9d657e9fea5167f`
Merge commit: `926c0129dbec7a5082576c0a2366b1fe378cd7e5`
