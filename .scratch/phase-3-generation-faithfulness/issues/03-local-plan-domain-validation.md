# 03: Local plan domain validation

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Local domain/schema validation is the authority for plan JSON: types, required fields, enums, and references. Parseable JSON is not enough for domain validity. Limited validation retries include concrete validation errors in model feedback. Optional provider `response_format` / JSON schema may be tried only if the gateway actually supports it—and must remain non-blocking (never a hard dependency). Verified at the plan-parse/validation seam with stubbed LLM responses.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Invalid domain shapes are rejected even when JSON braces parse
- [x] Required fields, types, enums, and references are enforced locally
- [x] Limited retries surface validation errors back to the model feedback
- [x] Optional structured-output is non-blocking / not required for success
- [x] Acceptance proven at the plan domain-validation seam with stubs

## Answer

`validate_plan_domain` is the local authority for plan JSON. A response can parse and still be rejected when required fields, types, dramatic-function enums, or NPC and location references fail. The planner retries once and feeds those concrete issues back into the model prompt. Provider `response_format` is optional: it is sent only when the gateway reports support, `strict` stays false, and a rejection falls back to a plain prompt so structured output cannot block generation. Book Fact prompt grounding and `<<<BOOK_EXCERPTS>>>` delimiters remain in place. `tests/test_plan_domain_validation.py` and `tests/test_prompt_grounding.py`: 24 passed.

Ticket commit: `e1097199d969e8171c3801f6efb67157129995d1`
Ticket tip: `319027073c449be1065a2dd0e5b861e9156456d0`
Merge commit: `5c538bf1c8615c31950a1cef02e119537f7bd83b`
