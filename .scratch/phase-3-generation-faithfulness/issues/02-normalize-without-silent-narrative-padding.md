# 02: Normalize without silent narrative padding

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Plan normalization no longer silently fabricates important narrative choices (session forks, approaches, or equivalent story facts) just to look complete. Prefer incompleteness or a directed retry when essential narrative structure is missing. Technical defaults that create no story facts may remain; any retained synthetic value must be explicitly marked (e.g. `source: "synthetic"` or equivalent). Structural completeness must require real model-authored narrative choices—generic forks must not satisfy completeness alone. Verified at the normalize/completeness seam.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] normalize_plan does not invent narrative session forks / approaches to fake completeness
- [x] Missing essential narrative structure yields incompleteness or directed retry, not silent padding
- [x] Retained synthetic technical defaults are explicitly marked as synthetic
- [x] Structural completeness no longer passes solely via generic fabricated forks
- [x] Acceptance proven at the normalize/completeness seam with deterministic fixtures

## Answer

`normalize_plan` no longer fabricates session forks or scene approaches to look complete. Generic "Session fork N: press the conflict or withdraw?" decisions and canned "Take the … approach" choices are dropped, choices and approaches marked synthetic are ignored, and structural completeness counts only real model-authored narrative choices. A plan missing those choices stays incomplete; planning sends that structural feedback into one directed retry instead of padding the plan. Technical defaults that create no story facts (placeholder scene names, session titles, dramatic function "escalation", NPC attitude "neutral") remain and are marked `sources.<field> = "synthetic"`. `tests/test_campaign_schema.py`: 19 passed. Also `tests/test_prompt_grounding.py`: 12 passed and `tests/test_plan_domain_validation.py`: 12 passed (43 total).

Ticket commit: `ca0ffdc0e949830da16fddd1ab6a355e24c767c8`
Merge commit: `8906fb7b2b746a10c4ac86f8df6cc2dd62b1a1c3`
