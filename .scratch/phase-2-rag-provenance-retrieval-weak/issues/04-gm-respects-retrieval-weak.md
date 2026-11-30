# 04: GM / lookup_rules respects Retrieval Weak

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** On a play turn and via `lookup_rules` (Mock LLM), when **Retrieval Weak** is true the model context signals insufficient book evidence: the GM must not assert specific book rules as confirmed fact; may retry lookup within existing tool-round limits; otherwise admits insufficiency or asks clarification; preset fallback only if explicitly labeled. Phase 1 DC honesty preserved: weak/successful lookup must not launder soft-fill into book-backed origin.

**Blocked by:** 03 — Typed retrieval + Retrieval Weak signal

**Status:** ready-for-agent

- [ ] Weak retrieval is visible in GM / lookup_rules context
- [ ] Specific book rules are not asserted as confirmed when weak
- [ ] Retry within existing MAX_TOOL_ROUNDS remains allowed
- [ ] Preset fallback, if used, is explicitly labeled
- [ ] Soft-fill DC origin remains non-book-backed despite lookup/tool success
- [ ] Atmospheric narration without book-fact claims still allowed
- [ ] Acceptance proven at the play-turn / lookup_rules seam with Mock LLM
