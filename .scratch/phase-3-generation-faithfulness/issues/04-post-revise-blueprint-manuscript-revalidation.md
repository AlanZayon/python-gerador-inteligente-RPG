# 04: Post-revise Blueprint↔manuscript revalidation

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** After rubric revise and quality/expand retries, the pipeline revalidates entity/name consistency and **Campaign Blueprint**↔manuscript alignment. A **Job** must not complete successfully when the final markdown contradicts the Blueprint. Misalignment yields explicit failure or directed retry. Blueprint changes only via an explicit validated process—not a silent rewrite inside the quality pass. Aligned expand/quality retries that improve thin manuscripts still succeed. Verified at the post-revise/quality completion seam.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] After revise/quality mutation that breaks Blueprint alignment, completion is blocked or retried with explicit failure
- [x] Successful Jobs keep Blueprint and final manuscript consistent (entities/references)
- [x] Blueprint is not silently rewritten by quality/revise passes
- [x] Aligned quality expand still improves thin manuscripts and can succeed
- [x] Clear error signal when alignment hard-fails
- [x] Acceptance proven at the post-revise/quality seam with stubs

## Answer

After rubric revise and quality/expand retries, `manuscript_alignment_issues` checks that planned NPC, faction, location, and front names, plus session titles or session-number references, still appear in the manuscript. Revise keeps looping while those issues remain and feeds them into the revise prompt. A quality expand that drops Blueprint entities is discarded; a later aligned retry can still be accepted. If the final manuscript still contradicts the Blueprint, completion fails the Job with `blueprint_contradiction` ("Campaign Blueprint contradicts the final manuscript; the Job cannot be completed") and does not store a rewritten Blueprint. An aligned expand of a thin manuscript still succeeds and keeps the original Blueprint entities and GM secrets. Book Fact grounding, `<<<BOOK_EXCERPTS>>>` delimiters, local plan domain checks, and normalize-without-padding stay in place. `tests/test_post_revise_blueprint_alignment.py`, `tests/test_prompt_grounding.py`, and `tests/test_plan_domain_validation.py`: 30 passed.

Ticket commit: `7170ea9030e31fbec91dc2bb8c08a483ebd0c620`
Ticket tip: `69ee2d2fbf9ad0f25ab2e9f3c624e6142d9f00f5`
Merge commit: `cd26265c3488f397a311dc436d428ee2440b1232`
