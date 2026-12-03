# 03: Release regression pack includes Memory Brief Gold Set

**What to build:** The documented release pytest selection includes the **Memory Brief Gold Set** tests from this phase (alongside the existing Phase 1–5 reliability pack). Phase 4 **Memory Brief** suites stay green and are not weakened. Running the documented command with stubs is enough to show the memory-eval slice has not regressed.

**Blocked by:** 02 — Embedding eval ranker + lexical-vs-embedding comparison

**Status:** ready-for-agent

- [ ] Documented release pytest command lists the Memory Brief Gold Set tests
- [ ] Pack run passes with stubs only (no live gateway)
- [ ] Phase 4 Memory Brief / play memory assertions are unchanged in meaning
- [ ] Baseline or pack docs note the Phase 6 memory-eval addition without reopening hybrid/OCR/Critic scope
