# 06: Phase 5 regression pack (F1–F4 + F5)

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** A documented, repeatable pytest selection that runs Phase 1–4 regression packs plus Phase 5 Turn Trace smoke and **Retrieval Gold Set** checks. Demonstrates pre-release reliability without a new deploy pipeline or SaaS. Does not weaken older suites.

**Blocked by:** 01 — Turn Trace for play/opening; 02 — Correlate retrieval telemetry to request_id; 03 — Job / generation Trace; 04 — Retrieval Gold Set + CI metrics; 05 — Trace non-leakage tests

**Status:** ready-for-agent

- [ ] Documented command/pack includes Phase 1–4 regression coverage
- [ ] Pack includes Turn Trace smoke
- [ ] Pack includes Retrieval Gold Set checks
- [ ] Pack includes Job/generation trace smoke and non-leakage coverage (directly or via deps)
- [ ] Phase 1–4 suites are not weakened to pass
- [ ] Acceptance proven as a Phase 5 regression pack runnable in CI with stubs
