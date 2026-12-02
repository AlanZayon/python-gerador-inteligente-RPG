# 07: Phase 3 regression pack

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** A focused regression pack proving Phase 3 did not reopen Phase 1–2 contracts: **Job** completed still requires a valid **Campaign Blueprint** (fail-closed); Retrieval Weak / Chunk Provenance play path remains intact; plan→write→revise happy path with Mock/`llm_fn` stubs still succeeds when content is aligned and valid. No frontend required. No weakening of Phase 1–2 suites to get green.

**Blocked by:** 01 — Prompt grounding contract + document delimiters; 02 — Normalize without silent narrative padding; 03 — Local plan domain validation; 04 — Post-revise Blueprint↔manuscript revalidation; 05 — Layered eval dimensions + hard gates; 06 — Adversarial injection tests

**Status:** ready-for-agent

- [ ] Job Blueprint fail-closed (Phase 1) still holds
- [ ] Retrieval Weak / Chunk Provenance play path (Phase 2) still holds
- [ ] Aligned plan→write→revise happy path succeeds with stubs
- [ ] Phase 1–2 suites are not weakened to pass
- [ ] Acceptance proven as a Phase 3 regression pack runnable in CI with stubs
