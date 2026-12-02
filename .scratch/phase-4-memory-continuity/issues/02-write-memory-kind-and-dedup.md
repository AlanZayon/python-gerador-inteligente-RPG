# 02: write_memory Memory Kind + dedup

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** `write_memory` accepts an optional validated **Memory Kind** (`observed` | `hypothesis` | `secret`, default `observed`). Invalid kind fails closed. Kind persists with the **Memory Entry** (lightweight JSON). Normalized duplicate text in the same campaign + scope + character/session key is rejected or idempotent no-op (no second row). Hypotheses remain recognizable as hypotheses when included in a brief. Kind does not grant visibility (orthogonal to scope).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Optional kind param validated; default observed; invalid kind errors
- [ ] Kind is persisted on the Memory Entry
- [ ] Normalized duplicate in same campaign/scope/(character|session) does not create a second row
- [ ] Hypothesis is labeled / distinguishable when present in a brief
- [ ] Kind does not change scope visibility rules
- [ ] Acceptance proven at the write_memory kind/dedup seam with fixtures
