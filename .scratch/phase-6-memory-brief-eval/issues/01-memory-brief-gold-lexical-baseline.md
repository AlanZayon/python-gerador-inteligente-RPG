# 01: Memory Brief Gold Set fixture + lexical baseline score

**What to build:** A versioned **Memory Brief Gold Set** of synthetic **Memory Entry** rows and labeled probes (zero-overlap paraphrase, older relevant vs recent noise, privacy negatives, and at least one probe where lexical selection already succeeds). An evaluator runs production **Memory Brief** selection as the black-box baseline: scope filters for GM and Character apply before ranking; primary metrics are Precision@k and recall of expected entry ids at the production Brief cap (default 12) and also at 5, on an uncapped production-style candidate pool. No embedding ranker yet—this ticket alone makes the lexical baseline measurable in CI without a live gateway.

**Blocked by:** None (can start immediately).

**Status:** resolved

- [x] Gold fixture JSON covers paraphrase/zero-overlap, older-vs-noise, privacy-negative, and lexical-success-anchor probe categories
- [x] Evaluator applies GM and Character scope filters before calling production **Memory Brief** selection
- [x] Precision@k and recall are reported at k=12 and k=5 on the uncapped pool
- [x] Tests pass with stubs/fixtures only (no live LLM gateway)
- [x] Play / opening **Memory Brief** wiring is unchanged

## Answer

The Memory Brief Gold Set scores synthetic Memory Entry probes with production `select_memory_brief` after the live GM and Character scope rules. On the uncapped pool, Precision@k and recall are reported at 5 and at the Brief cap (12). The zero-overlap paraphrase misses; the chapel entry outranks newer pier noise; Character A’s brief omits Character B’s private entry. No embedding ranker, and play/opening wiring is unchanged. `tests/test_memory_brief_gold_set.py`: 9 passed. With `tests/test_memory_brief.py`: 20 passed.

Claim commit: `14db2ba515e2bf7974af73b6a1786a958064589b`
Ticket commit: `9c00ece9c676894445172c3315ac5cac6cfd3d6a`
Integration tip `e0f53c83e873cc229c1fb24d534bed9104176f2b` was already contained; merge reported already up to date.
