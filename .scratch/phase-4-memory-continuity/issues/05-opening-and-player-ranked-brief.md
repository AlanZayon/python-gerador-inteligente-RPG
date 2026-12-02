# 05: Opening + player path use ranked Memory Brief

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** Session opening loads a ranked GM **Memory Brief** (not an empty list when eligible memories exist). Player-facing filtered memories (`memories_player` / character filter) use the same ranking under that **Character**’s scopes. Live GM turn and opening share one selection behavior so continuity does not diverge.

**Blocked by:** 01 — Ranked Memory Brief selection

**Status:** resolved

- [x] Opening GM brief is ranked and non-empty when eligible campaign/session/private-for-GM memories exist
- [x] Player filtered list is ranked under that character’s scopes only
- [x] Opening and live turn share the ranked selection behavior
- [x] Other GameSessions’ session-scoped rows still do not bleed in
- [x] Acceptance proven at the opening + player-path seam

## Answer

Session opening and the live GM turn both call `ranked_memory_briefs`, so they share one selection from the same player action, Blueprint Brief, and Campaign State. The GM brief ranks eligible campaign, this GameSession, and character-private rows by lexical relevance and recency, and is non-empty when those rows exist. `memories_player` uses that same ranking on the acting Character's scopes only: another character's private rows stay out, and session-scoped rows from other GameSessions do not bleed in. Privacy leak rejection, Memory Kind, normalized dedup, and Blueprint / Campaign State conflict rejection stay in place. `tests/test_play_memory.py`, `tests/test_memory_brief.py`, and `tests/test_play_opening_brief.py`: 42 passed.

Ticket commit: `fa1eef598c4dd0be227de6eb67049514c2e09788`
Ticket tip: `884574dced830061370c18a57e73eff99956ed57`
Merge commit: `9a970a669f4f3c17d10fba37ffdd6c497a9eb6e8`
