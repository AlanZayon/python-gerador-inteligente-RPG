# 03: Reject Memory Entry on Blueprint conflict

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** `write_memory` rejects a **Memory Entry** that grossly contradicts the **Campaign Blueprint** / **Entity Registry** (and hard **Campaign State** facts when cheap to check), with an explicit error and no row persisted. Heuristic lexical/rules—not NLI. Fail-closed emphasis on `observed` / `secret`; no silent falsehoods; no retcon-event bus (ADR 0018).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Conflicting write is rejected with an explicit error
- [x] No Memory Entry row is persisted on conflict
- [x] Checks cover gross Blueprint / Entity Registry contradictions (and cheap hard state when applicable)
- [x] observed/secret conflict path is fail-closed; no NLI dependency
- [x] Acceptance proven at the write conflict seam with fixtures

## Answer

`write_memory` calls `find_memory_conflict` before insert. Lexical phrase rules (not NLI, and not a retcon bus) reject a Memory Entry that denies an Entity Registry name, negates a short Blueprint role, attitude, or location function, or contradicts a cheap hard Campaign State fact (current location, quest status, NPC flag, active combat). A hit raises `MemoryError` with code `blueprint_conflict` and no row is persisted. Entity and state denials apply to every kind. Attribute negation is fail-closed for `observed` and `secret`; a `hypothesis` may record a role doubt but still cannot deny a planned entity. Ranked Memory Brief selection and Memory Kind / normalized dedup stay in place. `tests/test_play_memory_blueprint_conflict.py`, `tests/test_play_memory.py`, and `tests/test_memory_brief.py`: 49 passed.

Ticket commit: `439daee8df1d320285c2dfd5d9e39529d1211be9`
Ticket tip: `25e9bee256f958b156cbd008e6a06c8095e4c3bc`
Merge commit: `67fd9ff0425647283d09a32e49cda7e77c8ec42e`
