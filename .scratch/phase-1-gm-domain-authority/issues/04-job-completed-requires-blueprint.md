# 04: Job completed requires Blueprint

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** A generation **Job** may only reach `completed` when it has a valid normalized **Campaign Blueprint** (ADR 0009). Paths that today can finish manuscript-only (including fallback-full without seed) must fail explicitly with a clear functional error instead of succeeding. Partial manuscript may remain stored for debugging. `create_campaign_from_job` continues to reject missing Blueprint. Historical Jobs already marked `completed` without Blueprint are not bulk-rewritten.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] New terminal pipeline paths do not mark Job `completed` without a valid Blueprint
- [ ] Failure is explicit (status + functional error reason/code)
- [ ] Partial manuscript may exist for debug without implying playable success
- [ ] `create_campaign_from_job` still fails closed on missing Blueprint
- [ ] No mass rewrite of historical completed-without-Blueprint Jobs
- [ ] Acceptance proven at the Job → Campaign seam
