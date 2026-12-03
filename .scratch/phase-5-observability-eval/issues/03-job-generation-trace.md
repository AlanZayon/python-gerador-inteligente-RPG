# 03: Job / generation Trace

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** The generation pipeline / **Job** completion leaves a safe structural trace: prompt/template versions, hard-gate outcomes/codes, latency and tokens when present—without dumping manuscript, full **Campaign Blueprint**, or sheet text. Observes Phase 3 gates; does not redefine them.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Job/generation path records prompt/template versions on a safe trace
- [x] Hard-gate outcomes/codes are visible without full prose dumps
- [x] Latency/tokens appear when available
- [x] Manuscript, full Blueprint, and sheets are absent from the trace
- [x] Existing `quality_score` client contract is not broken
- [x] Acceptance proven at the Job/generation Trace seam with stubs

## Answer

Job completion stores a `generation_trace` on job status: prompt/template versions (a version and source hash for each generation template, plus which templates ran), hard-gate codes with pass/fail outcomes, and latency plus token counts when the model reports them. Gate messages, the manuscript, the full Campaign Blueprint, and sheet text stay off the trace. The existing `quality_score` client contract is unchanged. `tests/test_job_generation_trace.py`: 10 passed.

Ticket commit: `6aaef4d28f4297177c6734687fba0a1c2634a7b9`
Merge commit: `5b5997d5aacfd3b1e62443e436167d6310d96cc1`
