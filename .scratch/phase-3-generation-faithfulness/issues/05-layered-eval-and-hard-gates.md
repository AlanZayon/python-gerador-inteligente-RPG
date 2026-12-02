# 05: Layered eval dimensions + hard gates

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Evaluation reports separate dimensions—structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality—so a high narrative score cannot hide a critical failure. Hard gates fire only for critical violations: invalid plan domain/JSON after validation, severe Blueprint↔manuscript inconsistency after revise, and clear cross-system concepts vs a known preset. Existing structure / key_terms / rubric / `validate_campaign` checks remain complementary. Narrative quality stays soft/informative for hard-gate purposes. key_terms / grounded_terms stay coherent without pretending substring overlap equals entailment. Verified at the eval/hard-gate seam.

**Blocked by:** 03 — Local plan domain validation; 04 — Post-revise Blueprint↔manuscript revalidation

**Status:** resolved

- [x] Eval exposes the five dimensions separately (structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality)
- [x] Hard gate: invalid plan domain after validation
- [x] Hard gate: severe Blueprint↔manuscript inconsistency after revise
- [x] Hard gate: clear cross-system concept smoke case when preset is known
- [x] Narrative quality alone does not hard-fail a Job
- [x] Existing complementary checks are retained, not deleted
- [x] Acceptance proven at the layered-eval / hard-gate seam with stubs

## Answer

`evaluate_layered` reports structure, internal consistency, book faithfulness, Blueprint faithfulness, and narrative quality as separate dimensions. Hard gates fire only for an invalid plan domain after validation (`invalid_blueprint`), a severe Blueprint↔manuscript inconsistency (`blueprint_contradiction`), and a clear cross-system concept when the preset is known (`cross_system_concept`). Narrative quality stays scored and `hard_gate: false`, so a thin or strong narrative alone does not fail a Job. Structure gaps, duplicate planned names, and session-order problems stay informative. Book faithfulness lists key_terms and grounded_terms as present or absent and does not treat substring overlap as entailment (`asserts_book_fact: false`). Existing rubric, key_terms, and `validate_campaign` checks remain. Completion still fails closed on missing or invalid Blueprints and post-revise contradictions, and now also on a cross-system gate; the worker keeps that failure instead of replacing it with an empty-result error. Prompt grounding, normalize-without-padding, local plan domain checks, post-revise Blueprint revalidation, and adversarial injection stay in place. `tests/test_layered_eval.py`, `tests/test_adversarial_injection.py`, `tests/test_post_revise_blueprint_alignment.py`, and `tests/test_plan_domain_validation.py`: 42 passed.

Ticket commit: `769680899828badca611d721caf3a4c99ad5e607`
Ticket tip: `17485bccf7cc5d739e61784bb2b5f6117e133209`
Merge commit: `e537a89376f51a3ad2d49ce429c0e90bb3a6fe3b`
