# 06: Phase 1 regression pack at play + job seams

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** Close the Phase 1 acceptance loop: a focused regression pack at the approved seams demonstrates Blueprint-aware play, registry rejections, patch rules, Job fail-closed behavior, DC origin honesty, and safe observability. Existing combat, Roll Call, claim, and memory-privacy coverage stays green. Update the Phase 0 baseline matrix notes for gaps this phase covers (R-02, R-05, R-06, R-07, R-12 as applicable). No new product scope—verification and documentation of done.

**Blocked by:** 01 — Entity Registry gates world patches; 02 — Blueprint Brief on every GM turn; 03 — Character / quest / event / memory patch rules; 04 — Job completed requires Blueprint; 05 — DC origin honesty + minimal turn observability

**Status:** resolved

- [x] Play-turn seam tests cover Brief relevance, registry reject/accept, patch rules, secret non-leakage, and DC source
- [x] Job→Campaign seam tests cover fail-closed completion without Blueprint
- [x] Existing combat, Roll Call, claim, and memory-privacy regressions pass
- [x] Baseline / scenario matrix updated for Phase 1 gap movement
- [x] No out-of-scope Phase 2–6 work sneaks in under “regression”

## Answer

Existing seam tests from tickets 01–05 are the Phase 1 regression pack. No new tests and no Phase 2–6 product scope.

Play turn (`submit_player_action` + Mock LLM): Brief relevance and thin linkage, registry reject/accept, patch rules, GM Secret / private-memory non-leakage, and `dc_source` (`test_play_blueprint_brief.py`, `test_play_entity_registry.py`, `test_play_patch_rules.py`, `test_play_dc_observability.py`). Job → Campaign: manuscript-only and invalid Blueprint fail closed; historical completed rows stay; create still rejects them (`test_job_blueprint_completion.py`, `test_create_campaign_rejects_missing_blueprint`). Combat, Roll Call, claim, and memory privacy stayed green.

Focused pack: **112 passed, 1 failed** (~84s). The failure is `test_gm_turn_logs_correlation_without_secrets` (`assert 'gm_turn' in ''`) when that module runs after other play tests. Alone: **1 passed**. Full suite: **294 passed, 1 skipped** (~105s). Jobs table / Redis flake was not reproduced.

Baseline matrix: R-02, R-05, R-06, R-07, and R-12 moved from gap/partial to **covered**. R-04, R-10, and R-11 stay gap.

Commit: `d8ca6146948289c08512d249295d9d995f1a5766`
Integrate tip `61c1d88` was already the parent (merge already up to date).
