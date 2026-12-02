# 02: write_memory Memory Kind + dedup

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** `write_memory` accepts an optional validated **Memory Kind** (`observed` | `hypothesis` | `secret`, default `observed`). Invalid kind fails closed. Kind persists with the **Memory Entry** (lightweight JSON). Normalized duplicate text in the same campaign + scope + character/session key is rejected or idempotent no-op (no second row). Hypotheses remain recognizable as hypotheses when included in a brief. Kind does not grant visibility (orthogonal to scope).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Optional kind param validated; default observed; invalid kind errors
- [x] Kind is persisted on the Memory Entry
- [x] Normalized duplicate in same campaign/scope/(character|session) does not create a second row
- [x] Hypothesis is labeled / distinguishable when present in a brief
- [x] Kind does not change scope visibility rules
- [x] Acceptance proven at the write_memory kind/dedup seam with fixtures

## Answer

`write_memory` accepts an optional Memory Kind of `observed`, `hypothesis`, or `secret` (default `observed`). An invalid kind fails closed with `MemoryError`. Kind is stored on the Memory Entry JSON beside the text and returned on read; a missing or unknown stored kind reads back as `observed`. A normalized duplicate (case-folded, internal whitespace collapsed) in the same campaign, scope, and session or character key is rejected as `duplicate` and does not create a second row. Hypotheses are prefixed `[hypothesis]` in `memories_brief_for_prompt`. Kind labels trust only and does not change scope visibility. `tests/test_play_memory.py`: 19 passed.

Ticket commit: `d68fb307ac3276c1e60c410345ee1e87c7b348c7`
Merge commit: `374a340e9814472cbee50c208d33281dab8da0df`
