# 02: Normalize without silent narrative padding

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Plan normalization no longer silently fabricates important narrative choices (session forks, approaches, or equivalent story facts) just to look complete. Prefer incompleteness or a directed retry when essential narrative structure is missing. Technical defaults that create no story facts may remain; any retained synthetic value must be explicitly marked (e.g. `source: "synthetic"` or equivalent). Structural completeness must require real model-authored narrative choices—generic forks must not satisfy completeness alone. Verified at the normalize/completeness seam.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] normalize_plan does not invent narrative session forks / approaches to fake completeness
- [ ] Missing essential narrative structure yields incompleteness or directed retry, not silent padding
- [ ] Retained synthetic technical defaults are explicitly marked as synthetic
- [ ] Structural completeness no longer passes solely via generic fabricated forks
- [ ] Acceptance proven at the normalize/completeness seam with deterministic fixtures
