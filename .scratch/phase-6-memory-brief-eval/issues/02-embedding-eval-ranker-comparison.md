# 02: Embedding eval ranker + lexical-vs-embedding comparison

**What to build:** An evaluation-only embedding ranker for **Memory Brief** selection that embeds **Memory Entry** body text only (via the same local embedding stack used for books), ranks a pure similarity Brief (recency/id only on ties), and is never hooked into the GM turn or opening. Extending the **Memory Brief Gold Set** evaluator, compare production lexical selection vs this ranker on the same fixtures: report Precision@k / recall at 12 and 5, privacy-negative outcomes for both paths, latency figures (no CI wall-clock gate), and pool ablations (uncapped primary, chronological top-50-style, gold-only). Vectors stay ephemeral—no memory embedding column or vector store.

**Blocked by:** 01 — Memory Brief Gold Set fixture + lexical baseline score

**Status:** ready-for-agent

- [ ] Embedding ranker lives in an eval module and is not called from play/opening Brief assembly
- [ ] Only **Memory Entry** body text is embedded; kind/scope remain pre-rank filters
- [ ] Gold comparison reports lexical vs embedding metrics at k=12 and k=5
- [ ] Ablations include uncapped, top-50-style, and gold-only pools (uncapped is the authorization narrative)
- [ ] Privacy negatives show zero forbidden Character-private ids on the player Brief for both rankers
- [ ] Latency is reported for ADR use; CI does not assert hard wall-clock budgets
- [ ] Embeddings are stubbable so CI needs no live gateway; no schema/column for memory vectors
