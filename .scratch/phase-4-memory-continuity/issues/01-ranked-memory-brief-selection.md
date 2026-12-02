# 01: Ranked Memory Brief selection

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** The GM turn packs a **Memory Brief** by deterministic lexical relevance plus recency (player action, **Blueprint Brief** entities, active quests / hard **Campaign State** names), under GM scopes—not “oldest N of the newest window.” An older relevant **Memory Entry** can outrank a recent irrelevant one. Candidate pooling allows old relevant rows to surface. Selection is compared in tests against the chronological baseline. No embeddings.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Memory Brief uses relevance + recency ranking (not oldest-of-recent-window FIFO)
- [x] Older relevant Memory Entry can beat recent irrelevant under the same scopes
- [x] Candidate pool can surface memories older than the previous short chronological window
- [x] Tests compare ranked brief behavior against chronological baseline
- [x] No memory embeddings / vector store introduced
- [x] Acceptance proven at the Memory Brief selection seam with deterministic fixtures

## Answer

The GM turn packs a Memory Brief with `select_memory_brief`: lexical overlap with the player action, Blueprint Brief scene and entity names, and hard Campaign State names (scene, location, quest ids, NPC flags) outranks recency. Equal overlap prefers a newer `created_at`, then id. The live prompt ranks `list_memory_candidates_for_gm`, which is not capped at the newest chronological window, so an older relevant Memory Entry can beat a recent irrelevant one and can surface past the old newest-50 window. `list_memories_for_gm` stays the chronological list for other callers. No embeddings or vector store. Memory Kind and normalized dedup from ticket 02 remain: entries still carry kind, and hypotheses are still labeled `[hypothesis]` in the prompt brief. `tests/test_memory_brief.py` and `tests/test_play_memory.py`: 30 passed.

Ticket commit: `538f6ea9dd3f678fdb859f8a36a8b20c29a7d039`
Merge commit: `0b22791689ca1fa011757273c279a61eeaec840d`
