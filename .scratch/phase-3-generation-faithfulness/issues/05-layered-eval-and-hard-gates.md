# 05: Layered eval dimensions + hard gates

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Evaluation reports separate dimensions—structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality—so a high narrative score cannot hide a critical failure. Hard gates fire only for critical violations: invalid plan domain/JSON after validation, severe Blueprint↔manuscript inconsistency after revise, and clear cross-system concepts vs a known preset. Existing structure / key_terms / rubric / `validate_campaign` checks remain complementary. Narrative quality stays soft/informative for hard-gate purposes. key_terms / grounded_terms stay coherent without pretending substring overlap equals entailment. Verified at the eval/hard-gate seam.

**Blocked by:** 03 — Local plan domain validation; 04 — Post-revise Blueprint↔manuscript revalidation

**Status:** ready-for-agent

- [ ] Eval exposes the five dimensions separately (structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality)
- [ ] Hard gate: invalid plan domain after validation
- [ ] Hard gate: severe Blueprint↔manuscript inconsistency after revise
- [ ] Hard gate: clear cross-system concept smoke case when preset is known
- [ ] Narrative quality alone does not hard-fail a Job
- [ ] Existing complementary checks are retained, not deleted
- [ ] Acceptance proven at the layered-eval / hard-gate seam with stubs
