# 05: Opening + player path use ranked Memory Brief

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** Session opening loads a ranked GM **Memory Brief** (not an empty list when eligible memories exist). Player-facing filtered memories (`memories_player` / character filter) use the same ranking under that **Character**’s scopes. Live GM turn and opening share one selection behavior so continuity does not diverge.

**Blocked by:** 01 — Ranked Memory Brief selection

**Status:** ready-for-agent

- [ ] Opening GM brief is ranked and non-empty when eligible campaign/session/private-for-GM memories exist
- [ ] Player filtered list is ranked under that character’s scopes only
- [ ] Opening and live turn share the ranked selection behavior
- [ ] Other GameSessions’ session-scoped rows still do not bleed in
- [ ] Acceptance proven at the opening + player-path seam
