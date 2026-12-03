# Phase 6 — Memory Brief evaluation (conditional semantic track)

**Status:** resolved  
**Feature slug:** `phase-6-memory-brief-eval`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 6 / §13.4 only; §13.6 ADR gate)  
**Baseline:** `docs/ai/baseline.md` (lexical Memory Brief residual; ADR 0017 lock)  
**ADRs:** 0017 (lexical first); new adopt/reject ADR to be drafted from harness numbers (also respect 0002, 0009–0020)  
**Glossary:** **Memory Brief**, **Memory Brief Gold Set**, **Memory Entry**, **Memory Kind**, **Character-private knowledge**, **GM Secret**, **Campaign State**, **Blueprint Brief**, **Retrieval Gold Set**  
**Base branch (expected):** `integrate/phase-5-observability-eval` tip or `main` once Phase 5 is merged—whichever is the current reliability tip including Phases 1–5

---

## Problem Statement

Phase 4 ships a lexical **Memory Brief**: relevant older **Memory Entry** rows can outrank recent noise, but synonym/paraphrase queries with little or no token overlap are a known residual. Phase 6 of the roadmap allows memory embeddings only after a measured gain versus that lexical baseline (ADR 0017). Today there is no **Memory Brief Gold Set**, no fair offline comparison against production `select_memory_brief`, and no ADR decision artifact—so embeddings must not ship, yet the team also cannot *reject* them with evidence. Hybrid search, reranker, OCR, and Critic LLM remain unauthorized until their own measured ADRs.

## Solution

Run a **measure-first** Phase 6 slice for the memory track only:

1. Ship a **Memory Brief Gold Set** (versioned fixtures + probes) and an evaluator that compares production lexical **Memory Brief** selection to an embedding-ranked Brief built only for evaluation.
2. Keep the embedding ranker off the GM turn / opening path; vectors ephemeral; no memory embedding column or vector store.
3. Report Precision@k / recall, privacy non-leakage, pool ablations, and latency numbers suitable for a short ADR.
4. Draft a new adopt/reject ADR referencing 0017; a human confirms the decision. **Do not** wire embeddings into play in this cycle even if adopt is recommended—implementation is a follow-up.
5. Fold the gold tests into the documented release regression selection. Leave hybrid / rerank / OCR / Critic out of scope.

## User Stories

1. As a **developer**, I want a **Memory Brief Gold Set**, so that Brief selection can be scored like book retrieval.
2. As a **developer**, I want paraphrase probes with zero token overlap, so that the lexical residual is measurable.
3. As a **developer**, I want probes where an older relevant **Memory Entry** should beat recent noise, so that Phase 4 gains do not regress under either ranker.
4. As a **developer**, I want at least one probe where lexical selection already succeeds, so that the gold set anchors non-regression.
5. As a **developer**, I want privacy-negative probes, so that Character A never receives Character B’s private **Memory Entry** ids in a player Brief.
6. As a **Host**, I want **GM Secret** and **Character-private knowledge** bodies kept out of player-facing Brief results in the gold run, so that eval does not redefine privacy.
7. As a **developer**, I want the lexical baseline to call production **Memory Brief** selection, so that the ADR does not compare against a reimplemented toy ranker.
8. As a **developer**, I want an embedding ranker used only by eval, so that play behavior stays unchanged this cycle.
9. As a **developer**, I want that embedding ranker to embed only the **Memory Entry** body text, so that kind/scope stay authorization filters, not similarity features.
10. As a **developer**, I want scope filters applied before ranking for both rankers, so that privacy is a precondition of metrics.
11. As a **developer**, I want GM and Character Brief scopes covered, so that both production seams of ranked briefs are represented.
12. As a **developer**, I want Job / manuscript memory usage left untouched, so that generation scope does not expand this phase.
13. As a **developer**, I want ephemeral vectors only during eval, so that ADR 0017’s “no memory embedding column” holds until an adopt follow-up.
14. As a **developer**, I want reuse of the existing local embedding helper used for books, so that the experiment matches the repo’s embedding stack.
15. As a **developer**, I want CI to stub embeddings when needed, so that the gold set stays deterministic without a live LLM gateway.
16. As a **developer**, I want Precision@k and recall of expected **Memory Entry** ids at k equal to the production Brief cap (default 12), so that metrics match what the GM sees.
17. As a **developer**, I want @5 reported as well when cheap, so that tighter Briefs are visible in the ADR.
18. As a **developer**, I want uncapped production-style candidate pools as the primary metric condition, so that authorization reflects live loading.
19. As a **developer**, I want ablation rows for gold-only pools and a chronological top-50-style pool, so that tiny test pools cannot fake a win.
20. As a **developer**, I want latency of lexical vs embedding ranking reported, so that cost enters the ADR without flaky CI asserts.
21. As a **developer**, I want CI not to fail on wall-clock jitter, so that the pack stays stable.
22. As a **developer**, I want a written adopt/reject ADR with measured problem, baseline, alternatives, benefit, latency, maintenance, decision, and rollback, so that §13.6 is satisfied.
23. As a **developer**, I want ADR 0017 updated only to point at the successor decision, so that history stays readable.
24. As a **maintainer**, I want to confirm the ADR decision before it is treated as adopted, so that agents do not auto-ship embeddings.
25. As a **developer**, I want play / opening / Turn Trace left unchanged this cycle, so that measurement does not smuggle runtime ranking changes.
26. As a **developer**, I want hybrid search left unauthorized, so that BM25 work does not land under a memory ticket.
27. As a **developer**, I want reranker work left unauthorized, so that cross-encoders are not added “because RAG”.
28. As a **developer**, I want OCR / table extraction left unauthorized, so that the text-PDF path is untouched.
29. As a **developer**, I want Critic LLM left unauthorized, so that deterministic validation remains preferred.
30. As a **developer**, I want the Memory Brief Gold Set included in the documented release pytest selection, so that the eval cannot rot silently.
31. As a **developer**, I want Phase 4 Memory Brief tests left green and unweakened, so that lexical production behavior stays the baseline of record.
32. As a **developer**, I want glossary language (**Memory Brief Gold Set**, not “Semantic Memory” as an entity), so that tickets match the domain model.
33. As a **developer**, I want fixtures versioned as JSON beside the evaluator, so that probes are reviewable without reading only pytest.
34. As a **developer**, I want optional manual scenarios only if a clear gap appears, so that missing transcripts do not block the ADR.
35. As a **developer**, I want no new managed vector database, so that portfolio deploy constraints hold.
36. As a **developer**, I want no LangChain / multi-agent memory critic, so that architecture bans stay intact.
37. As a **developer**, I want a clear “implement embeddings in play” follow-up only after human adopt, so that this spec cannot be read as permission to wire runtime ranking.
38. As a **developer**, I want reject to ship harness + ADR without play embedding code, so that a negative result still closes the phase cleanly.
39. As a **Host**, I want campaign play continuity behavior unchanged while we measure, so that tables are not beta-testers for an unevaluated ranker.
40. As a **developer**, I want the three approved seams covered, so that Phase 6 acceptance for this slice is demonstrable.

## Implementation Decisions

### Scope and authority

- Implement **Phase 6 memory-evaluation slice only** (§13.4 + §13.6). Not a license for hybrid, rerank, OCR, or Critic.
- Measure-first: no GM turn / opening wiring of embedding-ranked Briefs; no Turn Trace fields for rank method until a future adopt implementation.
- ADR 0017 remains in force until the new ADR records adopt or reject.
- No schema change for memory embeddings; no per-campaign memory FAISS; no new vector SaaS.

### Memory Brief Gold Set

- Versioned JSON fixtures: synthetic **Memory Entry** rows (ids, body text, scopes, kinds, timestamps) plus probes (query/action and optional Blueprint Brief / Campaign State signals → expected ids, paraphrase/zero-overlap flags, privacy negatives, lexical-already-correct anchors).
- Evaluator loads fixtures, builds candidate lists, applies the same GM vs Character scope rules used in production **before** ranking, then scores both rankers.
- Primary pool: production-style uncapped candidates. Ablations: gold-only subset; chronological top-50-style pool. Authorization narrative uses uncapped metrics first.
- Metrics: Precision@k and recall of expected **Memory Entry** ids at k=production Brief limit (default 12), plus @5; privacy probes must show zero forbidden ids in the player Brief; report latency for both rankers without CI wall-clock gates.
- Categories required in v1: zero-overlap paraphrase; older relevant vs recent noise; privacy negatives; at least one lexical success anchor.

### Lexical baseline

- Call production **Memory Brief** selection (the live lexical ranker) as a black box with the same limit and signals the gold probe provides.
- Do not reimplement token overlap inside the test “approximately”.

### Embedding eval ranker

- Pure embedding similarity on **Memory Entry** body text only (not kind, not scope labels), same local embedding stack as book indexing, with test stubs for determinism.
- Recency/id tie-break only when similarity ties, documented in the eval module—not a hybrid lexical+embedding fusion.
- Lives in an eval-oriented module importable by tests; **not** hooked into ranked play Brief assembly this cycle.
- Vectors exist only for the duration of the evaluation run.

### ADR decision artifact

- After the harness produces numbers, draft a new short ADR: measured problem, lexical baseline, alternatives (stay lexical / pure embedding / defer fusion), expected benefit, latency/ops cost, maintenance, decision (adopt|reject), rollback plan.
- Point ADR 0017 at the successor.
- Human confirms before the ADR is treated as the project decision. Agents may draft; they must not silently auto-adopt into play code.
- Even under recommend-adopt, **this spec’s implementation stops at ADR + harness**; wiring play is out of scope here.

### Regression pack

- Add Memory Brief Gold Set tests to the documented release pytest selection (extend the Phase 5 command / add a Phase 6 eval pack entry that still includes prior packs as appropriate).
- Do not weaken or rewrite Phase 4 Brief suites to absorb embedding behavior.

### Test seams (approved)

1. **Memory Brief Gold Set evaluator** — fixtures + lexical-vs-embedding metrics, privacy, ablations, reported latency; embeddings stubbed in CI; no play wiring.
2. **Regression pack extension** — gold tests in the release selection.
3. **ADR adopt/reject artifact** — drafted from harness numbers; human-confirmed; no runtime seam.

Prefer existing production Brief selection and the shared embedding helper over new frameworks.

## Testing Decisions

### What makes a good test

- Assert external scores and id sets from fixtures (Precision@k, recall, forbidden ids absent), not internal token lists or model weights.
- Treat production lexical selection as the baseline oracle for “what lexical does today”.
- Keep runs deterministic under stubbed embeddings; optional local-model smoke must not be required for CI green.
- Do not assert hard wall-clock budgets in CI.

### What will be tested

- Gold fixture loads and evaluates without a live LLM gateway.
- Zero-overlap paraphrase probes expose lexical miss and whether embedding recovers expected ids (report either way—the ADR interprets).
- Older-relevant-vs-noise and lexical-success anchors behave as labeled.
- Privacy negatives: player Brief never contains another Character’s private entry ids; secret bodies are not required in traces (no new Turn Trace work).
- Ablation report includes uncapped, gold-only, and top-50-style conditions.
- Latency fields appear in the eval report object or test stdout/helpers used for the ADR.
- Documented regression selection includes the new gold tests and stays green with stubs.
- Play/opening Brief behavior remains the Phase 4 lexical path (no accidental hookup).

### Prior art

- Retrieval Gold Set evaluator and fixture JSON; Phase 4 `test_memory_brief` / play memory tests; ADR 0017; shared `embed_texts` stubbing patterns in retrieval gold; Phase 5 regression pack composition in baseline.md.

## Out of Scope

- Wiring embedding-ranked **Memory Brief** into GM turn, opening, or any feature flag in play.
- Memory embedding DB column, memory FAISS, or managed vector DB.
- Hybrid lexical+embedding fusion as the experiment (pure vs pure only).
- Hybrid BM25+vector book search, cross-encoder reranker, OCR/tables, Critic LLM.
- Job / manuscript memory ranking changes.
- New Turn Trace fields for rank method.
- Mandatory live campaign transcripts or production PDF corpus for this memory slice (book-retrieval corpus rules from the grill do not block this fixture-based memory ADR).
- LLM-as-judge for Brief quality.
- Auto-merging an adopt decision into runtime without a human-confirmed ADR and a follow-up implementation spec.

## Further Notes

- Grill locks: Q1B measure-first; Q3D memory track; Q4B embedding-ranked Brief (not a Semantic Memory entity); Q6D metrics+privacy; Q7A reject ships harness+ADR only; Q8B GM+Character; Q9A reuse book embedding helper; Q10A new ADR; Q11A recall/precision/privacy/latency budget in ADR; Q12B implement-later if adopt; Q13C ablations; Q14A glossary term shipped; Q15–Q30 as accepted in grill-with-docs.
- Code facts at spec time: `select_memory_brief` is lexical-only; Memory model has no embedding column; book embeddings are local MiniLM via the shared embed helper; Retrieval Gold Set is the pattern to mirror.
- Tickets 01–04 resolved under `.scratch/phase-6-memory-brief-eval/issues/`.
- Tracker: this file; tickets under `.scratch/phase-6-memory-brief-eval/issues/`.

## Review

- **Standards:** no hard breaches; judgement-only smells (duplicated scoring record / tie-break copy; gold harness reaches private memory helpers for DB-free scope filters). Left as-is—cheap, eval-only.
- **Spec:** one gap fixed before land—ADR 0017 must not read as “accept 0021 ⇒ production leaves lexical”; clarified that 0021 authorizes a follow-up only. Baseline residual 5 updated. ADR 0021 marked **accepted** on human confirm; play remains unwired. Latency in ADR is disclosed as stub/fixture timing, not MiniLM wall cost.
