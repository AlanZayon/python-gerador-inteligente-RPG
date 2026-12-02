# 01: Ranked Memory Brief selection

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** The GM turn packs a **Memory Brief** by deterministic lexical relevance plus recency (player action, **Blueprint Brief** entities, active quests / hard **Campaign State** names), under GM scopes—not “oldest N of the newest window.” An older relevant **Memory Entry** can outrank a recent irrelevant one. Candidate pooling allows old relevant rows to surface. Selection is compared in tests against the chronological baseline. No embeddings.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Memory Brief uses relevance + recency ranking (not oldest-of-recent-window FIFO)
- [ ] Older relevant Memory Entry can beat recent irrelevant under the same scopes
- [ ] Candidate pool can surface memories older than the previous short chronological window
- [ ] Tests compare ranked brief behavior against chronological baseline
- [ ] No memory embeddings / vector store introduced
- [ ] Acceptance proven at the Memory Brief selection seam with deterministic fixtures
