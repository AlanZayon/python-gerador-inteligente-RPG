# Adopt an embedding-ranked Memory Brief

**Status:** proposed. A human must accept this ADR before it is the project decision. Until then, production **Memory Brief** selection stays the lexical ranker from ADR 0017, and the GM turn and opening stay unwired.

ADR 0017 held a memory vector store and an embedding column until a measured recall gain beat lexical **Memory Brief** selection. On the **Memory Brief Gold Set**, the authorization pool is the uncapped scope-filtered candidate list. There an eval-only embedding ranker reaches recall@5 and recall@12 of 1.0, against a lexical recall of 0.8 at both cutoffs. The gap is one zero-overlap paraphrase. This draft recommends adopting that ranker in a follow-up. Hybrid fusion, a memory vector database, and play wiring are outside this decision.

## Measured problem

Lexical **Memory Brief** selection misses a **Memory Entry** whose body shares no tokens with the player action. On probe `sunstone-paraphrase` ("sacred gem" / "shrine" against "The reliquary holds the sunstone beneath the altar."), the uncapped lexical brief omits `mem-sunstone`: recall@5 and recall@12 are 0. The same pool's other four probes already recall their expected ids (`ledger-anchor`, `chapel-older-than-pier`, `char-a-oath`, `gm-sees-private-oath`). Aggregate lexical recall@5 and recall@12 are therefore 0.8 (4/5). The gold set has five synthetic probes, so the entire aggregate gap is that one paraphrase.

## Baseline

Production `select_memory_brief` is the baseline, called as a black box after the same GM and Character scope filters the live path uses. Limit is the production cap, 12. The harness also scores @5. On the uncapped pool, lexical precision@5 is 0.2 (1/5) and precision@12 is 1/12. Privacy probe `char-a-oath` puts `mem-a-oath` first and leaves `forbidden_ids_in_brief` empty: Character A's player brief does not contain Character B's private id `mem-b-oath`.

## Alternatives

- **Stay lexical.** Reject the embedding ranker and leave ADR 0017 as the production rule. The paraphrase miss remains.
- **Pure embedding rank (recommended).** Embed **Memory Entry** body text only, with the player action plus **Blueprint Brief** and **Campaign State** names as the query. Rank by similarity. Recency, then id, breaks ties. Kind and scope stay pre-rank filters, as on the lexical path. The ranker measured here lives in the gold evaluator and uses fixture vectors in CI.
- **Chronological top-50, then either ranker.** Ablation, not a candidate for production. Newest-50 drops `mem-sunstone` (created 2020-01-01) before ranking, so both rankers stay at recall@5 and recall@12 of 0.8 and the paraphrase recall stays 0. Embeddings do not recover an entry the candidate window already discarded. Live loading is the uncapped candidate list, which is the pool this decision uses.
- **Gold-only pool.** Ablation. The candidate list is the probe's expected ids, and lexical recall rises to 1.0 at both cutoffs too (paraphrase recall@12 is 1.0). A tiny pool must not authorize the change.
- **Hybrid lexical-plus-embedding fusion, a memory embedding column, or a memory vector store.** Unmeasured in this comparison. They stay unauthorized. Book hybrid search, a cross-encoder reranker, OCR, and a Critic LLM stay unauthorized as well.

## Expected benefit

On the uncapped pool, embedding recall@5 and recall@12 are 1.0. `mem-sunstone` is the first id on the paraphrase probe. The other four probes keep the same recall they have under lexical selection, including the older chapel entry ahead of newer pier noise and the lexical success anchor. Precision rises only by that recovered hit: precision@5 is 0.24 (6/25) and precision@12 is 0.1 (1/10). Absolute precision stays low because a probe expects one or two ids inside a 12-row brief. The benefit is recall of the zero-overlap paraphrase, on the pool shape production already loads.

Privacy negatives stay clean for both rankers on every pool. Character A's brief still excludes `mem-b-oath`, including when that private entry shares the query vector. Scope filtering before ranking is what keeps the player brief clean. Similarity is not an authorization feature.

## Latency and ops cost

`compare_memory_brief_gold_rankers` records `latency_seconds` for each ranker on each pool. CI checks that the value is a non-negative float and does not fail on wall-clock jitter. Those timings are fixture-vector inner products. One local run ranked the uncapped pool in a few milliseconds lexical and under a millisecond embedding. That run does not load MiniLM. A follow-up that calls the shared `embed_texts` helper on live **Memory Entry** bodies will pay model load and inference that this gold run does not measure. There is no new managed vector database and no per-campaign memory FAISS in this decision.

## Maintenance

The **Memory Brief Gold Set** stays in the eval pack with embeddings stubbed, so CI does not load the model. Scope filters stay in front of whichever ranker a follow-up calls. Body text is the only embedded field. The local embedding stack is the one book indexing already uses. GM turn, opening, and Turn Trace keep the Phase 4 lexical path until a separate implementation ticket after this ADR is accepted. No **Memory** embedding column ships with this draft, so the table stays as it is.

## Decision

**Adopt** an embedding-ranked **Memory Brief** for a follow-up implementation: uncapped scope-filtered candidates, body-text similarity, production brief cap. The authorization numbers are the uncapped recall lift from 0.8 to 1.0, with precision up by the same paraphrase hit and privacy negatives still empty.

This status is **proposed**. Acceptance is a human confirmation on this ADR or on the Phase 6 ticket. Agents must not treat the recommendation as final, and must not hook the ranker into play under that recommendation alone.

## Rollback

While this ADR is proposed, production keeps `select_memory_brief`. After a follow-up wires embedding ranking, rollback is to call that lexical function again from the GM turn and opening. This decision adds no column and no vector store, so rollback has no migration. A later storage choice, if any, has to keep lexical selection working without reading stored vectors.
