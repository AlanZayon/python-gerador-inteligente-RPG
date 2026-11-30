# 04: Job completed requires Blueprint

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** A generation **Job** may only reach `completed` when it has a valid normalized **Campaign Blueprint** (ADR 0009). Paths that today can finish manuscript-only (including fallback-full without seed) must fail explicitly with a clear functional error instead of succeeding. Partial manuscript may remain stored for debugging. `create_campaign_from_job` continues to reject missing Blueprint. Historical Jobs already marked `completed` without Blueprint are not bulk-rewritten.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] New terminal pipeline paths do not mark Job `completed` without a valid Blueprint
- [x] Failure is explicit (status + functional error reason/code)
- [x] Partial manuscript may exist for debug without implying playable success
- [x] `create_campaign_from_job` still fails closed on missing Blueprint
- [x] No mass rewrite of historical completed-without-Blueprint Jobs
- [x] Acceptance proven at the Job → Campaign seam

## Answer

A Job reaches `completed` only with a structurally complete normalized Campaign Blueprint. Manuscript-only generation, including fallback-full with no seed, fails as `missing_blueprint`. A plan object that normalizes but is not structurally complete fails as `invalid_blueprint`. Both leave status `failed`, expose that code plus a functional message on job status, and keep the partial manuscript key for debugging. `create_campaign_from_job` still rejects a historical completed Job with no Blueprint (`missing_blueprint`) and rejects these new failures as `job_not_ready`. No migration rewrites old Jobs.

Commit: `b6060f1b44ea020f914c1097ac10b015f7bbd8b8`
