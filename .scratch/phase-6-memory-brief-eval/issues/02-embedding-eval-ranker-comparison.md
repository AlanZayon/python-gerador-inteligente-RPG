# 02: Embedding eval ranker + lexical-vs-embedding comparison

**What to build:** An evaluation-only embedding ranker for **Memory Brief** selection that embeds **Memory Entry** body text only (via the same local embedding stack used for books), ranks a pure similarity Brief (recency/id only on ties), and is never hooked into the GM turn or opening. Extending the **Memory Brief Gold Set** evaluator, compare production lexical selection vs this ranker on the same fixtures: report Precision@k / recall at 12 and 5, privacy-negative outcomes for both paths, latency figures (no CI wall-clock gate), and pool ablations (uncapped primary, chronological top-50-style, gold-only). Vectors stay ephemeral—no memory embedding column or vector store.

**Blocked by:** 01 — Memory Brief Gold Set fixture + lexical baseline score

**Status:** resolved

- [x] Embedding ranker lives in an eval module and is not called from play/opening Brief assembly
- [x] Only **Memory Entry** body text is embedded; kind/scope remain pre-rank filters
- [x] Gold comparison reports lexical vs embedding metrics at k=12 and k=5
- [x] Ablations include uncapped, top-50-style, and gold-only pools (uncapped is the authorization narrative)
- [x] Privacy negatives show zero forbidden Character-private ids on the player Brief for both rankers
- [x] Latency is reported for ADR use; CI does not assert hard wall-clock budgets
- [x] Embeddings are stubbable so CI needs no live gateway; no schema/column for memory vectors

## Answer

`rank_memory_brief_by_embedding` lives in `services/play/memory_brief_gold.py`. It embeds **Memory Entry** body text only, with the player action plus Blueprint Brief and Campaign State names as the query, and ranks by inner product. A newer `created_at` wins on a similarity tie, then id. `compare_memory_brief_gold_rankers` scores that ranker against production `select_memory_brief` after the same GM and Character scope filters. Play, opening, Turn Trace, and `memory.py` do not call it. The Memory table has no embedding column.

On the uncapped pool, which is the authorization narrative, lexical recall at 5 and at 12 stays 0.8 because the zero-overlap sunstone probe misses, and embedding recall is 1.0 at both cutoffs. Precision@5 is 0.2 lexical and 0.24 embedding; precision@12 is 1/12 lexical and 0.1 embedding. The gold-only ablation lifts lexical recall to 1.0 as well, so that tiny pool is not the number to authorize on. Chronological top-50 drops `mem-sunstone` before ranking, and both rankers then recall 0.8. Character A’s player Brief has an empty forbidden-id list for both rankers on every pool, including when Character B’s private entry shares the query vector. Each ranker and pool reports `latency_seconds`; tests only require a non-negative float. The comparison uses fixture vectors, so CI does not load the embedding model. An unstubbed call uses `services.rag.embeddings.embed_texts`.

`tests/test_memory_brief_gold_set.py` with `tests/test_memory_brief.py`: 31 passed.

Claim commit: `200dc2a3d35ba8e2bea0adf9b2071957de0c29bf`
Implementation commit: `2b69b7e1fd1b2d093faadc87d19409a251498175`
Integration tip `6fe4798b1b7064f5870d52180885f1fbb8b54386` was already contained; merge reported already up to date.
