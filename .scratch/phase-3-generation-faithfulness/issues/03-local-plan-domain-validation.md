# 03: Local plan domain validation

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Local domain/schema validation is the authority for plan JSON: types, required fields, enums, and references. Parseable JSON is not enough for domain validity. Limited validation retries include concrete validation errors in model feedback. Optional provider `response_format` / JSON schema may be tried only if the gateway actually supports it—and must remain non-blocking (never a hard dependency). Verified at the plan-parse/validation seam with stubbed LLM responses.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Invalid domain shapes are rejected even when JSON braces parse
- [ ] Required fields, types, enums, and references are enforced locally
- [ ] Limited retries surface validation errors back to the model feedback
- [ ] Optional structured-output is non-blocking / not required for success
- [ ] Acceptance proven at the plan domain-validation seam with stubs
