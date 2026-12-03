# 03: Job / generation Trace

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** The generation pipeline / **Job** completion leaves a safe structural trace: prompt/template versions, hard-gate outcomes/codes, latency and tokens when present—without dumping manuscript, full **Campaign Blueprint**, or sheet text. Observes Phase 3 gates; does not redefine them.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Job/generation path records prompt/template versions on a safe trace
- [ ] Hard-gate outcomes/codes are visible without full prose dumps
- [ ] Latency/tokens appear when available
- [ ] Manuscript, full Blueprint, and sheets are absent from the trace
- [ ] Existing `quality_score` client contract is not broken
- [ ] Acceptance proven at the Job/generation Trace seam with stubs
