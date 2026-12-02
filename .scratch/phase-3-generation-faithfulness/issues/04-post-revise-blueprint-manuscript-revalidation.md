# 04: Post-revise Blueprint↔manuscript revalidation

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** After rubric revise and quality/expand retries, the pipeline revalidates entity/name consistency and **Campaign Blueprint**↔manuscript alignment. A **Job** must not complete successfully when the final markdown contradicts the Blueprint. Misalignment yields explicit failure or directed retry. Blueprint changes only via an explicit validated process—not a silent rewrite inside the quality pass. Aligned expand/quality retries that improve thin manuscripts still succeed. Verified at the post-revise/quality completion seam.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] After revise/quality mutation that breaks Blueprint alignment, completion is blocked or retried with explicit failure
- [ ] Successful Jobs keep Blueprint and final manuscript consistent (entities/references)
- [ ] Blueprint is not silently rewritten by quality/revise passes
- [ ] Aligned quality expand still improves thin manuscripts and can succeed
- [ ] Clear error signal when alignment hard-fails
- [ ] Acceptance proven at the post-revise/quality seam with stubs
