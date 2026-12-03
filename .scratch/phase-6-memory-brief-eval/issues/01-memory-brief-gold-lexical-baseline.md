# 01: Memory Brief Gold Set fixture + lexical baseline score

**What to build:** A versioned **Memory Brief Gold Set** of synthetic **Memory Entry** rows and labeled probes (zero-overlap paraphrase, older relevant vs recent noise, privacy negatives, and at least one probe where lexical selection already succeeds). An evaluator runs production **Memory Brief** selection as the black-box baseline: scope filters for GM and Character apply before ranking; primary metrics are Precision@k and recall of expected entry ids at the production Brief cap (default 12) and also at 5, on an uncapped production-style candidate pool. No embedding ranker yet—this ticket alone makes the lexical baseline measurable in CI without a live gateway.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Gold fixture JSON covers paraphrase/zero-overlap, older-vs-noise, privacy-negative, and lexical-success-anchor probe categories
- [ ] Evaluator applies GM and Character scope filters before calling production **Memory Brief** selection
- [ ] Precision@k and recall are reported at k=12 and k=5 on the uncapped pool
- [ ] Tests pass with stubs/fixtures only (no live LLM gateway)
- [ ] Play / opening **Memory Brief** wiring is unchanged
