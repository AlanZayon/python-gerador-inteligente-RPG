# 05: Trace non-leakage tests

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Automated tests that fail if full prompts, sheet text, **GM Secret**, or **Character-private knowledge** content appear in Turn Trace logs, persisted observability, or Job traces. Complements allowlists—does not rely on scrub alone. Covers play/opening traces after correlation lands.

**Blocked by:** 01 — Turn Trace for play/opening; 02 — Correlate retrieval telemetry to request_id

**Status:** ready-for-agent

- [ ] Tests fail if GM Secret text appears in turn observability/logs under test
- [ ] Tests fail if Character-private knowledge text appears in traces under test
- [ ] Tests fail if full prompt/sheet bodies appear in the safe allowlist paths
- [ ] Correlated retrieval fields still do not include chunk text
- [ ] Acceptance proven at the non-leakage seam with fixtures
