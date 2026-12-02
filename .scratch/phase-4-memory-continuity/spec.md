# Phase 4 — Memory continuity and relevance-ranked Memory Brief

**Status:** resolved  
**Feature slug:** `phase-4-memory-continuity`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 4 only; P-09)  
**Baseline:** `docs/ai/baseline.md` (R-10 memory relevance / continuity)  
**ADRs:** 0017, 0018 (also respect 0002, 0009–0016)  
**Glossary:** **Memory Entry**, **Memory Kind**, **Memory Brief**, **Character-private knowledge**, **Campaign Blueprint**, **Entity Registry**, **Campaign State**, **Blueprint Brief**, **Game Master Runtime**  
**Base branch (expected):** `integrate/phase-3-generation-faithfulness`

---

## Problem Statement

During play, important facts can be forgotten because the GM prompt packs memories chronologically: a recent window is taken, then the oldest rows of that window become the brief—so old but relevant **Memory Entry** rows lose to irrelevant recent noise, and session opening often starts with an empty memory list. Writes accept almost any text without checking the **Campaign Blueprint**, without deduplication, and without distinguishing observed fact from hypothesis. **Character-private knowledge** relies heavily on substring scrubbing, which paraphrases can bypass. Continuity feels random rather than relevance-guided.

## Solution

Make play memory selection and writing honest about relevance, scope, and conflict.

1. Replace FIFO-only prompt packing with a deterministic **Memory Brief**: rank candidates by lexical relevance (player action, **Blueprint Brief** entities, active quests / hard **Campaign State** names) plus recency, under the caller’s scopes.
2. Keep retention/storage policy as-is this phase; improve who enters the brief (including a candidate pool that can surface older relevant rows).
3. Harden `write_memory`: optional validated **Memory Kind** (`observed` | `hypothesis` | `secret`, default `observed`); reject normalized duplicates in the same campaign/scope/(character|session); reject writes that grossly contradict Blueprint / Entity Registry (and hard Campaign State when cheap)—no silent falsehoods (ADR 0018).
4. Treat `kind` and scope as orthogonal: visibility is scope; trust/labeling is kind. Hypotheses are labeled in the brief; observed/secret fail closed on conflict.
5. Session opening and player-facing filtered lists use the same ranked selection under their scopes (opening no longer ships an empty GM memory list by default).
6. Privacy: scopes remain fail-closed; scrub stays complementary; tests cover paraphrase / indirect leak attempts. No memory embeddings or new vector store (ADR 0017).

## User Stories

1. As a **Host**, I want old decisive facts recalled when the scene matches them, so that the table does not contradict last session’s outcomes.
2. As a **Player**, I want irrelevant recent chatter not to crowd out what matters, so that the GM stays coherent.
3. As a **Host**, I want session opening to remember campaign continuity, so that we do not restart amnesiac.
4. As a **GM Runtime**, I want a size-limited **Memory Brief**, so that prompts stay bounded.
5. As a **developer**, I want lexical ranking without embeddings, so that CI stays deterministic and cheap.
6. As a **Host**, I want memory writes that contradict the Blueprint rejected, so that false “canon” is not stored.
7. As a **developer**, I want explicit conflict errors on `write_memory`, so that tools/tests can assert fail-closed behavior.
8. As a **GM Runtime**, I want hypotheses labeled, so that speculation is not treated as observed fact.
9. As a **Host**, I want duplicate memories not re-saved, so that the store does not bloat with clones.
10. As a **Player**, I want only my **Character-private knowledge** in my filtered view, so that others’ secrets stay hidden.
11. As a **Host**, I want the GM to still see private truths internally, so that adjudication stays fair.
12. As a **developer**, I want paraphrase leak tests, so that scrub-only defenses are not trusted alone.
13. As a **Player**, I want public table narration not to paste other characters’ private text, so that spoilers are reduced.
14. As a **developer**, I want ranking compared to the chronological baseline in tests, so that R-10 progress is visible.
15. As a **GM Runtime**, I want ranking signals from the current action and Blueprint Brief, so that scene-local entities boost recall.
16. As a **GM Runtime**, I want active quests / hard state names to influence ranking, so that ongoing goals stick.
17. As a **developer**, I want scopes `session` | `campaign` | `character_private` preserved, so that Phase 4 does not redesign visibility.
18. As a **Host**, I want `kind=secret` not to imply player visibility, so that kind and scope stay orthogonal.
19. As a **developer**, I want invalid `kind` rejected, so that the tool contract stays strict.
20. As a **GM Runtime**, I want default `kind=observed` when omitted, so that existing callers keep working.
21. As a **developer**, I want no new `read_memory` tool required, so that the automatic brief remains the recall path.
22. As a **Host**, I want Phase 3 faithfulness and Phase 2 Retrieval Weak left alone, so that memory work does not reopen RAG/generation.
23. As a **developer**, I want Mock/stubbed DB fixtures for memory tests, so that CI needs no live LLM.
24. As a **Player**, I want `memories_player` ranked under my filter, so that my client context is also relevance-aware.
25. As a **Host**, I want retention/purge policy unchanged this phase, so that we only change selection.
26. As a **developer**, I want conflict checks to be lexical/rule heuristics, so that we do not depend on NLI models.
27. As a **GM Runtime**, I want rejected conflicting writes not to partial-commit, so that the DB stays clean.
28. As a **Host**, I want event metadata for memory writes to stay free of raw private text in logs, so that observability stays safe.
29. As a **developer**, I want opening and live turn to share one selection path, so that behavior does not diverge.
30. As a **Host**, I want session-scoped memories isolated to the current **GameSession**, so that other rooms do not bleed in.
31. As a **developer**, I want campaign-scoped memories available across sessions when relevant, so that long-arc facts survive.
32. As a **Player**, I want claiming rules for private writes preserved, so that unclaimed characters cannot receive private rows via the tool.
33. As a **developer**, I want size caps on content retained, so that a single write cannot blow the prompt.
34. As a **GM Runtime**, I want brief entries truncated consistently, so that one long memory cannot monopolize the budget.
35. As a **Host**, I want no silent promotion of improvisation into Blueprint via memory, so that Entity Registry authority holds.
36. As a **developer**, I want glossary terms used in tickets/tests, so that language matches ADRs 0017–0018.
37. As a **Host**, I want frontend unchanged unless a contract truly requires it, so that scope stays backend/runtime.
38. As a **developer**, I want the five approved seams covered, so that Phase 4 acceptance is demonstrable.
39. As a **Host**, I want Unknown Information still not asserted as Book Fact; memory recall does not invent book rules.
40. As a **developer**, I want a focused regression that Phase 1–3 contracts still hold after memory changes.

## Implementation Decisions

### Scope and authority

- Implement **Phase 4 only** (P-09 / R-10). Preserve Phases 1–3: Blueprint authority, Retrieval Weak, generation faithfulness, Job fail-closed.
- No memory embeddings, no new vector store, no LangChain memory layer (ADR 0017).
- No retcon-event bus; no new `read_memory` tool; no new purge/FIFO retention redesign.

### Memory Brief selection

- Build a deterministic ranked **Memory Brief** (default top-K ≈ 12, configurable in the same spirit as today).
- Signals: lexical overlap with player action text, **Blueprint Brief** entity names, active quests / hard **Campaign State** identifiers, plus recency (`created_at`).
- Candidate pool must allow older relevant **Memory Entry** rows to surface (do not keep “oldest 12 of newest 50” as the prompt rule).
- Apply caller scopes: GM list vs character filter remain distinct; ranking runs after/within scope rules.
- Opening narration loads a ranked GM brief (not an empty list by default).
- Player-facing filtered memories use the same ranking under that character’s scopes.

### Writing and Memory Kind

- `write_memory` accepts optional `kind`: `observed` | `hypothesis` | `secret` (default `observed`); invalid → error.
- Persist kind in the existing JSON payload (lightweight; avoid mandatory heavy migrations unless unavoidable).
- Normalized exact duplicate in same campaign + scope + character/session key → reject or idempotent no-op (no second row).
- Gross contradiction with **Campaign Blueprint** / **Entity Registry** (and hard Campaign State when cheap) → reject write with explicit error (ADR 0018). Heuristic, testable, not NLI.
- `hypothesis` may store when not hard-conflicting policy says so; brief labels hypotheses; conflict fail-closed emphasizes `observed` / `secret`.
- Kind and scope are orthogonal.

### Privacy

- Keep `session` | `campaign` | `character_private`.
- GM may know private truths in internal context; other players must not receive others’ private rows.
- Substring scrub remains complementary; do not treat it as sole defense. Add paraphrase / indirect leak tests.
- Do not log raw private memory text in observability events.

### Test seams (approved)

1. Memory Brief ranking (relevance+recency; old relevant vs recent irrelevant; vs chronological baseline).
2. `write_memory` hardening (kind, dedup, Blueprint conflict reject).
3. Scopes / privacy / leak attempts.
4. Opening + player filtered path use ranked selection.

Prefer deterministic fixtures over live LLM.

## Testing Decisions

### What makes a good test

- Assert external behavior at the four seams: which memories enter the brief, write accept/reject outcomes, scope visibility, opening/player path contents.
- Deterministic fixtures; no live LLM required.
- Positive and negative cases; do not weaken Phase 1–3 suites.

### What will be tested

- Old relevant **Memory Entry** selected over recent irrelevant under the same scopes.
- Chronological baseline comparison shows the new brief is not FIFO-of-window.
- Duplicate write rejected/no-op; conflicting write rejected; invalid kind rejected; default kind observed.
- Hypothesis labeled in brief; observed/secret conflict path fail-closed.
- `character_private` not exposed to other characters’ filters / public paths under test.
- Opening GM brief non-empty when eligible campaign memories exist.
- Player filtered list ranked and scoped.
- Regression: Entity Registry / Retrieval Weak / generation faithfulness not reopened.

### Prior art

- Existing memory unit tests, play runtime/GM tool tests, observability tests that omit private memory text, Phase 1–3 regression packs.
- Baseline R-10.

## Out of Scope

- Phase 5 observability platforms / gold sets as a program.
- Phase 6 advanced improvements; memory embeddings / new VDB.
- `read_memory` / `search_memory` / `forget_memory` tools.
- Full retcon or “explicit world event” subsystem for legal contradictions.
- Redesigning retention purge / hard delete policies.
- Frontend redesign for memory UI.
- Reopening book RAG, Retrieval Weak calibration, or Phase 3 generation gates.
- NLI / LLM-based conflict detection.

## Further Notes

- Decisions locked in grill-with-docs Q1–Q21.
- Code facts at grill time: newest-150 → keep 50 → brief takes oldest 12 of that window; opening uses empty memories; `content_json` is `{"text": ...}` only; no Blueprint check on write; scrub is substring/token based.
- Suggested next: `/to-tickets`, then `/implement-spec` from Phase 3 integrate tip.
- Tracker: this file; tickets under `.scratch/phase-4-memory-continuity/issues/`.

## Review

Review findings were fixed at merge `b0d79abd94e8676a381c4ce6449411ff123d0d95`: session opening stays on the scene and Character-private knowledge stays off the table. Status stays resolved.
