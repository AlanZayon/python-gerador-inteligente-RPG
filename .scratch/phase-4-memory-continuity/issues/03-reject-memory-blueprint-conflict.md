# 03: Reject Memory Entry on Blueprint conflict

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** `write_memory` rejects a **Memory Entry** that grossly contradicts the **Campaign Blueprint** / **Entity Registry** (and hard **Campaign State** facts when cheap to check), with an explicit error and no row persisted. Heuristic lexical/rules—not NLI. Fail-closed emphasis on `observed` / `secret`; no silent falsehoods; no retcon-event bus (ADR 0018).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Conflicting write is rejected with an explicit error
- [ ] No Memory Entry row is persisted on conflict
- [ ] Checks cover gross Blueprint / Entity Registry contradictions (and cheap hard state when applicable)
- [ ] observed/secret conflict path is fail-closed; no NLI dependency
- [ ] Acceptance proven at the write conflict seam with fixtures
