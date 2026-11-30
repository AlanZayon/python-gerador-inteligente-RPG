# 01: Entity Registry gates world patches

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** On a play turn with Mock LLM, world-state updates that reference an NPC or location outside the **Entity Registry** (or an ambiguous normalized name) are rejected with a structured functional error and leave **Campaign State** unchanged. Updates that reference a valid **Planned Entity** still apply. Registry membership comes from the **Campaign Blueprint** (NPCs, locations, factions, fronts, mysteries) via strict name normalization (trim, casefold/lower, collapse whitespace; no fuzzy match). Phase 1 remains reject-only for new entities (ADR 0010).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Entity Registry is derived from the Campaign Blueprint for NPCs, locations, factions, fronts, and mysteries
- [x] Name normalization is deterministic; collisions / ambiguous references fail closed
- [x] Invalid `update_world_state` entity references return structured error and do not persist
- [x] Valid Planned Entity references on world patches still persist
- [x] Acceptance proven at the play-turn seam (`submit_player_action` + Mock LLM)

## Answer

`update_world_state` now checks `location` and `npc_flags` keys against an Entity Registry built from the Campaign Blueprint (NPCs, locations, factions, fronts, mysteries). Names are trim + casefold + collapsed whitespace, with no fuzzy match. An unknown name returns `unknown_entity`; two Planned Entity rows that normalize to the same name return `ambiguous_entity`. Either rejection leaves that patch unwritten. A unique Planned Entity still persists, including case and whitespace variants. Phase 1 does not create Dynamic Entities.

Commit: `73a93c8d1b84930a066bb3a5cb33ef8090e99c6e`
