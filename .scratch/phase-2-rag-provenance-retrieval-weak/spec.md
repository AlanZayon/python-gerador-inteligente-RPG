# Phase 2 — RAG provenance, Retrieval Weak, and grounded play

**Status:** ready-for-agent  
**Feature slug:** `phase-2-rag-provenance-retrieval-weak`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 2 only)  
**Baseline:** `docs/ai/baseline.md` (gap R-04; R-03 partial)  
**ADRs:** 0012, 0013 (also respect 0002, 0009–0011 from Phase 1)  
**Glossary:** root `GLOSSARY.md` — **BookIndex**, **Chunk Provenance**, **Retrieval Weak**

---

## Problem Statement

When players ask about rules or lore from the uploaded rulebook, the system returns top-k FAISS neighbors without saying whether those neighbors are actually relevant, and without tying chunks back to source pages. Page markers are stripped before chunking, so **Chunk Provenance** is lost. The GM can continue as if the book supported a rule even when retrieval is empty, stub-scored, or weak. Hosts and developers cannot tell whether an answer was grounded, weakly grounded, or invented, and legacy indexes cannot gain page metadata without a clear reindex story.

## Solution

Make retrieval results explicit and honest, and make the Game Master respect insufficiency.

1. Preserve **Chunk Provenance** (`page_start` / `page_end`) through extract → clean → chunk → index for newly built indexes.
2. Read legacy indexes tolerantly: missing pages mean unknown, never guessed; rebuild only via explicit force/reindex; record a chunk-pipeline/schema version in index metadata; warn when pages are absent.
3. Expose typed retrieval outcomes: results, original scores, provenance when known, configuration used, and a **Retrieval Weak** flag with a reason when possible.
4. Default weak heuristic (pre-calibration): weak when there is no index, when excerpts are empty, or when the only hits are non-useful stubs (e.g. forced score 0.0). Real scored hits with no configured floor → not-weak, but the prompt always includes scores and an instruction not to assert specific book rules without support; telemetry records score distributions for later calibration.
5. When **Retrieval Weak**, the GM must not assert specific book rules as confirmed fact; may retry `lookup_rules` within existing `MAX_TOOL_ROUNDS`; otherwise admit insufficiency / ask for clarification; preset fallbacks only if explicitly labeled (same honesty pattern as `dc_source` / `preset_scale`).
6. Improve play query construction with deterministic templates/heuristics by intent (rules/mechanics, lore, entity, procedure)—no LLM query expansion.
7. Generation continues to share the same **BookIndex** per book and inherits page metadata on chunks when present; a full generation-side weak gate is not required in this phase.

## User Stories

1. As a **Player**, I want rules answers to reflect what is actually in the book, so that the table is not playing invented procedures.
2. As a **Player**, I want the GM to say when the book does not support an answer, so that we are not misled by confident invention.
3. As a **Player**, I want lore questions to retrieve setting material—not only combat mechanics—so that exploration feels grounded.
4. As a **Host**, I want chunks tied to page ranges when indexes are rebuilt, so that I can audit where a claim came from.
5. As a **Host**, I want old campaigns to keep working on legacy indexes without forced surprise reindexes, so that play is not broken by an upgrade.
6. As a **Host**, I want an explicit way to rebuild indexes for provenance, so that I can opt into cost/CPU knowingly.
7. As a **developer**, I want retrieval to return scores and a weak flag, so that behavior is testable and observable.
8. As a **developer**, I want no hard-coded “magic” similarity cutoff treated as gospel, so that we do not fake calibration.
9. As a **developer**, I want configurable threshold hooks for later gold-set calibration, so that Phase 5 can tighten without rewriting contracts.
10. As the **Game Master Runtime**, I want rules excerpts in context to carry weakness and scores, so that the model is instructed correctly.
11. As the **Game Master Runtime**, I want `lookup_rules` to surface the same typed contract, so that tool retries see insufficiency clearly.
12. As the **Game Master Runtime**, I want empty index / empty hits / stub scores to count as **Retrieval Weak**, so that absence is not treated as permission to invent.
13. As the **Game Master Runtime**, when hits have real scores and no floor is configured, I want not-weak plus cautious prompt language, so that we stay honest without a fake cutoff.
14. As the **backend**, I want page markers preserved through cleaning in a form that chunking can map to ranges, so that provenance survives indexing.
15. As the **backend**, I want spanning chunks to store page intervals, so that cross-page text is not falsely pinned to one page.
16. As the **backend**, I want legacy `chunks.json` without page fields to load without error, so that old FAISS dirs remain usable.
17. As the **backend**, I want `meta.json` to record chunk-pipeline/schema version, so that operators can see what an index contains.
18. As the **backend**, I want `ensure_indexed` not to rebuild solely because the schema version changed, so that jobs do not suddenly burn CPU.
19. As a **developer**, I want logs/warnings when page metadata is missing on an index in use, so that gaps are visible.
20. As a **developer**, I want deterministic query templates for mechanics vs lore vs entity vs procedure, so that retrieval intent is controllable and cheap.
21. As a **developer**, I want generation packing to keep using the same on-disk index and to pass through page fields when present, so that we do not fork corpora.
22. As a **Host**, I want Mock-LLM tests to prove weak-evidence behavior without a live gateway, so that CI stays deterministic.
23. As a **Player**, I want Roll Call / combat / Blueprint authority from Phase 1 to keep working, so that RAG work does not regress the table.
24. As a **developer**, I want R-04 in the baseline matrix to move toward covered, so that Phase 2 acceptance is visible.
25. As a **developer**, I want R-03 to improve (mechanics and lore paths), so that retrieval is not mechanics-only.
26. As the **Game Master Runtime**, I want `rag_hit` / DC origin honesty from Phase 1 preserved—successful lookup must not relabel soft-fill DC as book-backed—so that weak retrieval cannot launder origin.
27. As a **developer**, I want FAISS `IndexFlatIP` + normalized embeddings to remain, so that we evolve rather than replace the store.
28. As a **Host**, I want no mandatory frontend changes in this phase, so that `pdf-translate-vue` stays untouched.
29. As a **developer**, I want telemetry of score distributions and weak rates without logging full private sheet/secret content, so that calibration data is safe.
30. As a **developer**, I want opening-chunk stubs with score 0.0 not to count as strong evidence, so that padding does not defeat **Retrieval Weak**.
31. As a **Player**, I want the GM to still narrate atmospherically when rules evidence is weak, so that play does not freeze—only book-fact claims are constrained.
32. As a **developer**, I want MAX_TOOL_ROUNDS unchanged unless a measured need appears, so that cost/latency stay bounded.
33. As a **Host**, I want documentation of how to force-reindex for provenance, so that ops is not tribal knowledge.
34. As a **developer**, I want unit tests that cleaning does not destroy page association, so that provenance regressions fail fast.
35. As a **developer**, I want play-turn tests where weak retrieval yields non-assertive rules behavior, so that the product contract is enforced at the seam.
36. As the **backend**, I want typed retrieval reasons when weak (e.g. no_index, empty, stub_scores, below_floor when configured), so that debugging is precise.
37. As a **developer**, I want no LangChain / hybrid BM25 / reranker / managed vector DB in this phase, so that scope stays reversible.
38. As a **Host**, I want campaigns whose books were indexed before provenance to keep playing, so that upgrades are non-destructive.
39. As a **developer**, I want generation lane packing unchanged in spirit, only richer chunk metadata when available, so that Phase 3 can own faithfulness gates.
40. As a **developer**, I want glossary terms **Chunk Provenance** and **Retrieval Weak** used in tickets and tests, so that language stays consistent.

## Implementation Decisions

### Scope and authority

- Implement **Phase 2 only**. Backend remains authority for retrieval honesty; the LLM must not invent book rules when evidence is insufficient (ADR 0012).
- Preserve Phase 1 contracts: Blueprint Brief, Entity Registry, Job fail-closed, DC origin honesty, patch rules.
- Keep FAISS per `book_id`; no hybrid search, reranker, new vector DB, or LangChain (roadmap + grilling Q32).

### Chunk Provenance (ADR 0013)

- Preserve page association from PDF extract through clean and chunk. Do not strip markers in a way that loses mapping; spanning chunks store `page_start`/`page_end`.
- Never invent page numbers without evidence.
- Legacy indexes: load without pages; treat provenance as unknown; do not delete indexes silently.
- Record chunk-pipeline/schema version in index metadata.
- Rebuild for provenance only via explicit force/reindex paths; `ensure_indexed` must not auto-rebuild solely on version bump; warn when pages are missing.

### Typed retrieval and Retrieval Weak (ADR 0012)

- Retrieval outputs include: results, original scores, provenance when known, decision config, `retrieval_weak` (or equivalent), and reason when weak.
- Default heuristic without calibrated floor: weak if no index, empty excerpts, or only non-useful stub hits (e.g. forced 0.0 scores). Real scored hits with no configured floor → not weak; always pass scores + caution instruction; emit telemetry for calibration.
- Optional configurable floor may exist for later use but must not be presented as measured truth until calibrated; avoid scattered hardcodes.
- Play `lookup_rules` and turn-time rules retrieval share this contract.
- Do not change `rag_hit` into “book-backed DC” based on mere tool success when evidence is weak/soft-fill remains `preset_scale`.

### GM behavior when weak

- Prompt informs that evidence is insufficient for confirming specific rules.
- No asserting specific book rules as confirmed facts.
- May retry `lookup_rules` with a better query within existing tool-round limits.
- Otherwise admit insufficiency or ask clarification.
- Preset fallback only if explicitly labeled as such.
- Atmospheric narration without book-fact claims remains allowed.

### Query construction

- Deterministic templates/heuristics by intent: rules/mechanics, lore/setting, entity, procedure.
- No LLM-based query expansion in this phase.
- Generation lane packing may continue as today; inherit page metadata on selected chunks when present.
- Full generation-side weak gate deferred (Phase 3 territory).

### Observability

- Record safe signals: weak flag/reason, score summaries, chunk ids, page ranges when known, query category if applicable.
- Do not dump private sheets, GM secrets, or full book text into indiscriminate logs.

### Compatibility

- Same on-disk index shared by generation and play.
- Document operator steps for force reindex.
- No Alembic required unless a true DB persistence need appears; prefer index metadata files.

### Test seams (approved)

1. **Indexing/chunking** — page provenance preserved; legacy-tolerant reads; no invented pages.
2. **Typed retrieval** — scores + provenance + **Retrieval Weak** heuristic/reasons.
3. **Play turn / `lookup_rules` with Mock LLM** — weak ⇒ non-assertive book-rule behavior; deterministic lore vs mechanics query paths observable at this seam.

## Testing Decisions

### What makes a good test

- Assert external behavior at the three approved seams: chunk/index metadata, retrieval return contract, and GM/tool behavior under weak vs sufficient evidence.
- Prefer deterministic fixtures and Mock LLM over live embeddings/gateway where possible; when embeddings are required, keep tests local and stable.
- Cover positive (real hit path still works), negative (no index / empty / stubs → weak), and legacy (chunks without pages still load).
- Do not weaken Phase 1 play/job tests to get green.

### What will be tested

- Clean/chunk/index path retains page ranges for multi-page and single-page text.
- Legacy index load without page fields.
- Retrieval weak reasons for no_index / empty / stub; not-weak path with real scores when floor unset.
- Play/`lookup_rules`: weak evidence does not authorize invented specific rules; prompt/context carries weak signal and scores.
- Query category/templates affect retrieval input deterministically (observable via query string or tagged telemetry in tests).
- Regression: Phase 1 combat, Roll Call, registry, Brief, job fail-closed still pass in relevant suites.

### Prior art

- RAG: existing chunking, pdf_text, retrieval, context_packer, rag_main_flow, play gm live retrieval scoping tests.
- Play: Mock LLM turn tests from Phase 1 (`blueprint_brief`, `entity_registry`, `dc_observability`, etc.).
- Baseline gaps R-04 (primary), R-03 (improve lore path).

## Out of Scope

- Calibrated numeric similarity threshold presented as measured truth (gold set / Phase 5).
- Hybrid BM25, cross-encoder reranker, managed vector DB, LangChain/LlamaIndex.
- OCR / table extraction (Phase 6 conditional).
- Prompt-injection hardening for PDF/sheet content as system instructions (Phase 3).
- Generation faithfulness gates and padding policy (Phase 3).
- Memory relevance ranking (Phase 4).
- Full gold set and SaaS tracing (Phase 5).
- Frontend changes to show pages/scores unless a backend contract break forces it (none expected).
- Changing MAX_TOOL_ROUNDS without measured need.
- Auto-reindex on every job because schema version bumped.
- Multi-agent or microservice splits.

## Further Notes

- Product decisions locked in grill-with-docs Q30–Q44; Phase 1 remains on `integrate/phase-1-gm-domain-authority` as the expected base for implementation work.
- Code facts at grill time: `clean_text` strips page markers; chunks lack pages; `search` returns scores with no floor; play `top_k≤4`; `rag_hit` is tool-ok not score-quality; reindex via `force=True` / scripts / RAG route; generation and play share FAISS per `book_id`.
- Suggested next skill: `/to-tickets` against this spec, then `/implement-spec`.
- Tracker: this file is the spec; tickets under `.scratch/phase-2-rag-provenance-retrieval-weak/issues/`.
