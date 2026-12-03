# 03: Release regression pack includes Memory Brief Gold Set

**What to build:** The documented release pytest selection includes the **Memory Brief Gold Set** tests from this phase (alongside the existing Phase 1–5 reliability pack). Phase 4 **Memory Brief** suites stay green and are not weakened. Running the documented command with stubs is enough to show the memory-eval slice has not regressed.

**Blocked by:** 02 — Embedding eval ranker + lexical-vs-embedding comparison

**Status:** resolved

- [x] Documented release pytest command lists the Memory Brief Gold Set tests
- [x] Pack run passes with stubs only (no live gateway)
- [x] Phase 4 Memory Brief / play memory assertions are unchanged in meaning
- [x] Baseline or pack docs note the Phase 6 memory-eval addition without reopening hybrid/OCR/Critic scope

## Answer

`tests/test_phase6_regression_pack.py` is the Phase 6 regression pack. `phase6_regression_command()` is the Phase 5 release selection plus `tests/test_memory_brief_gold_set.py` (20 tests). The command is copied in `docs/ai/baseline.md` under Phase 6 acceptance. Phase 4 Memory Brief assertions were not rewritten: `tests/test_phase4_regression_pack.py` still calls production `select_memory_brief`, and `tests/test_play_memory.py` stays in the command. `tests/test_play_hardening.py` stays out. Log-sensitive retrieval modules stay ahead of play suites. Stubs and fixture vectors only. Hybrid search, a reranker, OCR, and a Critic LLM stay unauthorized. No play embedding ranker was wired.

Pack command (`python-gerador-inteligente-RPG\venv\Scripts\python.exe -m pytest`): **279 passed** (~139s). Pin `tests/test_phase6_regression_pack.py -q`: **3 passed**. After the integrate merge, the pin plus the gold file: **23 passed**.

Claim commit: `3ff20711f782439df12b52798f8f1824887259f8`
Implementation commit: `9dce3d2094d05e304498de817b02123961c67883`
Merged integrate tip `7a18969ee397d23f57101b65d29bebddfc19ae72` (ADR 0021 docs only). Merge commit: `258e0207385d5d93780870aacc93f9d92a679719`
