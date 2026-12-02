# 04: Scopes, privacy, and leak tests

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** Preserve `session` | `campaign` | `character_private`. GM may know private truths in internal context; other players must not receive others’ **Character-private knowledge**. **Memory Kind** remains orthogonal to scope. Substring scrub stays complementary, not the sole defense. Tests cover paraphrase and indirect leak attempts. Observability must not dump raw private memory text.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] character_private rows are not exposed on other characters’ filtered views
- [x] GM internal context may still include private truths per existing GM rules
- [x] Kind and scope stay orthogonal in tests
- [x] Paraphrase / indirect leak attempts are covered; scrub is not the only asserted defense
- [x] Observability paths under test omit raw private memory text
- [x] Acceptance proven at the scopes/privacy seam

## Answer

`filter_memories_for_character` returns `character_private` rows only for that character. The GM candidate list and `memories_gm` still include every character's private truths; `memories_player` stays on the filtered layer. Memory Kind stays orthogonal to scope: who can see a row is decided by scope and owner, and normalized dedup still keys on campaign, scope, and owner. A `session` or `campaign` write that copies or restates private knowledge raises `MemoryError` with code `private_leak` and persists nothing. Substring scrub of table narration is complementary: reworded sentences that keep most of a private memory's distinctive words are withheld, and tool results, events, notes, and observability are redacted so they are not a second copy of the raw text. The acting character can still see their own private tool result. Ranked Memory Brief selection and Blueprint / Campaign State conflict rejection stay in place. `tests/test_play_memory.py`, `tests/test_play_dc_observability.py`, `tests/test_memory_brief.py`, and `tests/test_play_memory_blueprint_conflict.py`: 62 passed.

Ticket commit: `9bfd620cc655f1858c3401c350f78cff23151ac2`
Ticket tip: `717ef8e6590c447505ad0241f09583a75be0387d`
Merge commit: `b4bb104d8b4250a35c61c910f7b886b5e5d556fc`
