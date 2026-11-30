# 04: GM / lookup_rules respects Retrieval Weak

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** On a play turn and via `lookup_rules` (Mock LLM), when **Retrieval Weak** is true the model context signals insufficient book evidence: the GM must not assert specific book rules as confirmed fact; may retry lookup within existing tool-round limits; otherwise admits insufficiency or asks clarification; preset fallback only if explicitly labeled. Phase 1 DC honesty preserved: weak/successful lookup must not launder soft-fill into book-backed origin.

**Blocked by:** 03 — Typed retrieval + Retrieval Weak signal

**Status:** resolved

- [x] Weak retrieval is visible in GM / lookup_rules context
- [x] Specific book rules are not asserted as confirmed when weak
- [x] Retry within existing MAX_TOOL_ROUNDS remains allowed
- [x] Preset fallback, if used, is explicitly labeled
- [x] Soft-fill DC origin remains non-book-backed despite lookup/tool success
- [x] Atmospheric narration without book-fact claims still allowed
- [x] Acceptance proven at the play-turn / lookup_rules seam with Mock LLM

## Answer

Play turns and `lookup_rules` call `retrieve_typed`. A missing index, empty hits, or stub-only scores set **Retrieval Weak** on the GM context, the live prompt, and the tool result, with an instruction not to assert specific book rules as fact. Public narration drops sentences that state a book rule as confirmed while that turn has no supported evidence; atmospheric lines stay. `lookup_rules` may still run for all `MAX_TOOL_ROUNDS` (3). A soft-filled DC stays `preset_scale`, is spoken as a preset, and a weak lookup does not set `rag_hit`. A supported turn stays not-weak, and a later weak lookup does not erase it. Lore query templates stay on the ticket 05 path.

Acceptance is `tests/test_play_gm_retrieval_weak.py`.

Commit: `47a7ce4` Keep the GM from treating Retrieval Weak as a confirmed book rule.
Merged integrate tip `b9bde17` as `88d87a9`.
