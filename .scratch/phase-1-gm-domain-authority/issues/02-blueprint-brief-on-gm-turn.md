# 02: Blueprint Brief on every GM turn

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** Every GM turn builds a deterministic, size-limited **Blueprint Brief** as the canonical play context (ADR 0011). The brief prioritizes the current manuscript session/scene and related **Planned Entity** entries, constraints, and active story elements; when linkage is weak it stays honestly thin without inventing relationships. Opening/hook material is an input/mode of this builder, not a parallel channel. **GM Secret** appears only in private GM context—never in player payloads, public events, or TTS/narration. Verifiable via what the Mock LLM receives and non-leakage tests.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Every GM turn includes a Blueprint Brief in the LLM-facing context
- [x] Relevant planned entities for the current scene/session appear; unrelated bulk does not dominate
- [x] Weak scene linkage yields a limited safe summary (no fabricated links)
- [x] Brief ordering is deterministic and respects a configurable size budget
- [x] GM Secret is absent from public/player/TTS paths
- [x] Opening/hook is folded into the Brief builder (no dual parallel channel)
- [x] Acceptance proven at the play-turn seam with Mock LLM

## Answer

Every GM flight and the session opening build one Blueprint Brief (`services/play/gm/blueprint_brief.py`) and put it on the LLM context. A matching manuscript scene keeps that session's planned NPCs, location, named factions, and named fronts, sorted by name. Another session's entities stay out. No scene match yields `linkage: thin` (campaign identity plus the planned opening hook, empty relevant entities). An empty blueprint yields `linkage: absent` and does not invent a premise. `BLUEPRINT_BRIEF_MAX_CHARS` (default 4000) caps the serialized brief. `secrets_gm` and NPC secrets sit only under `gm_private`; narration, public events, and TTS drop those phrases and their distinctive tokens. `build_opening_brief` is now the session-opening mode of this builder, and the live prompt reads `blueprint_brief` rather than a parallel `opening_brief`.

Proven at `submit_player_action` with a capturing Mock LLM in `tests/test_play_blueprint_brief.py`.

Commit: `2ed6382df457aaafb90b89a4827f478a84647d1f`
Merged integrate tip: `db6d79b1a22d1c2e2e1b5d15b501d4f1db803e90`
