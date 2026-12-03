# 06: Phase 5 regression pack (F1–F4 + F5)

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** A documented, repeatable pytest selection that runs Phase 1–4 regression packs plus Phase 5 Turn Trace smoke and **Retrieval Gold Set** checks. Demonstrates pre-release reliability without a new deploy pipeline or SaaS. Does not weaken older suites.

**Blocked by:** 01 — Turn Trace for play/opening; 02 — Correlate retrieval telemetry to request_id; 03 — Job / generation Trace; 04 — Retrieval Gold Set + CI metrics; 05 — Trace non-leakage tests

**Status:** resolved

- [x] Documented command/pack includes Phase 1–4 regression coverage
- [x] Pack includes Turn Trace smoke
- [x] Pack includes Retrieval Gold Set checks
- [x] Pack includes Job/generation trace smoke and non-leakage coverage (directly or via deps)
- [x] Phase 1–4 suites are not weakened to pass
- [x] Acceptance proven as a Phase 5 regression pack runnable in CI with stubs

## Answer

`tests/test_phase5_regression_pack.py` is the Phase 5 regression pack. One documented pytest selection reruns the Phase 1–4 packs plus Turn Trace smoke, retrieval correlation, the Retrieval Gold Set, Job generation trace, and trace non-leakage. Older suites are not edited. `tests/test_play_hardening.py` stays out of the selection because of the known caplog order flake and still runs under `pytest -q`. Log-sensitive retrieval modules stay ahead of play suites. Stubs only. The command is copied in `docs/ai/baseline.md`. R-03 moves to covered via the gold set on a synthetic BookIndex. No Phase 5 product behavior was added in this pack.

Re-ran on the integrate merge: `python -m pytest tests/test_phase5_regression_pack.py -q` — 2 passed.

Ticket commit: `7e088884c0ff398eeb968f315d140970c2b55d03`
Merge commit: `eb630441e9c7caff1a4addf19e6dde4588e7298e`
