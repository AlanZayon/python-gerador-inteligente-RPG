# Phase 5 — Observability, continuous evaluation, and regression

**Status:** resolved  
**Feature slug:** `phase-5-observability-eval`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 5 only; §12)  
**Baseline:** `docs/ai/baseline.md` (make reliability measurable; support R-03 gold neighbors; harden observability residuals)  
**ADRs:** 0019, 0020 (also respect 0002, 0009–0018)  
**Glossary:** **Turn Trace**, **Prompt Version**, **Retrieval Gold Set**, **Retrieval Weak**, **Chunk Provenance**, **Job**, **Campaign Blueprint**, **GM Secret**, **Character-private knowledge**  
**Base branch (expected):** `main` (includes Phases 1–4)

---

## Problem Statement

Hosts and developers cannot reliably debug or regress AI behavior: a GM turn’s retrieval is not joined to the turn’s correlation id, prompt/context identity is incomplete beyond the Blueprint Brief hash, generation Jobs do not leave a safe structural trace, there is no **Retrieval Gold Set** for Precision@k, and “release readiness” is an informal pile of tests rather than a documented pack. Full prompts and private content must stay out of logs, but without a clear **Turn Trace** contract, investigators either lack evidence or risk logging secrets.

## Solution

Make reliability measurable and debuggable with local, privacy-safe instrumentation and deterministic evaluation—no SaaS required.

1. Formalize a **Turn Trace** for play turns and openings: `request_id`, **Prompt Version** / context-builder versions, retrieved chunk ids with scores and **Chunk Provenance**, **Retrieval Weak**, tools, latencies, tokens when available—never full prompts, sheets, **GM Secret**, or private memory text (ADR 0020).
2. Correlate retrieval telemetry to the same `request_id` as the turn; include `request_id` on the persisted play `gm_narration` observability subset (opening already has it).
3. Add a minimal **Job** / generation trace for plan→write→revise / completion: prompt versions, hard-gate outcomes, latency/tokens when present—without dumping manuscript or full Blueprint.
4. Ship a **Retrieval Gold Set** as repo fixtures + pytest metrics (Precision@k, empty/false-positive rates); no live gateway required for CI.
5. Document a repeatable regression command covering Phase 1–4 packs plus Phase 5 gold/trace smoke.
6. Keep instrumentation local (logs/events allowlists). No Langfuse/OTel/LangSmith in this phase (ADR 0019). No new trace database. No frontend for layered dims / Turn Trace. Tokens yes; monetary cost deferred.

## User Stories

1. As a **developer**, I want every GM turn tied to a `request_id`, so that logs and events can be correlated.
2. As a **developer**, I want retrieval chunk ids and scores on that same id, so that I can see what the model was grounded on.
3. As a **developer**, I want **Prompt Version** / context-builder hashes on the turn, so that prompt changes are comparable.
4. As a **Host**, I want private sheets and secrets never appearing in traces, so that debugging does not leak the table.
5. As a **developer**, I want opening turns to carry the same Turn Trace contract, so that cold-open bugs are investigable.
6. As a **developer**, I want `request_id` on persisted play `gm_narration` observability, so that history matches logs.
7. As a **developer**, I want Job generation steps to leave safe traces, so that failed faithfulness gates are diagnosable.
8. As a **developer**, I want hard-gate codes on Job traces, so that `invalid_blueprint` / contradiction / cross-system failures are visible without full prose dumps.
9. As a **developer**, I want a **Retrieval Gold Set** in CI, so that Precision@k regressions are caught.
10. As a **developer**, I want empty/no-evidence queries labeled in the gold set, so that weak/empty behavior is tested.
11. As a **developer**, I want mechanics vs lore queries in the gold set, so that intent templates stay honest.
12. As a **developer**, I want entity-name queries in the gold set, so that proper nouns are covered.
13. As a **developer**, I want false-positive rates measured, so that off-topic hits are visible.
14. As a **developer**, I want layered faithfulness/continuity checks to stay deterministic, so that LLM-as-judge is not required.
15. As a **developer**, I want Phase 3 dimensional eval reused as fixtures/scripts, so that we do not rebuild rubrics.
16. As a **developer**, I want a documented pytest pack for pre-release, so that “green enough to ship” is repeatable.
17. As a **developer**, I want Phase 1–4 regression packs included in that command, so that memory/RAG/faithfulness do not silently regress.
18. As a **developer**, I want Turn Trace smoke in that pack, so that observability contracts stay green.
19. As a **developer**, I want gold-set smoke in that pack, so that retrieval metrics stay green.
20. As a **developer**, I want tokens in/out when the gateway provides usage, so that cost-ish signals exist without a price table.
21. As a **developer**, I want latency per stage when cheap, so that slow tools/TTS/LLM are separable.
22. As a **developer**, I want tool validation aggregates on the trace, so that reject rates are visible without args.
23. As a **developer**, I want **Retrieval Weak** on the turn trace, so that weak turns are findable.
24. As a **developer**, I want page ranges with chunk ids when known, so that **Chunk Provenance** is investigable.
25. As a **Host**, I want Character-private knowledge omitted from traces, so that other players’ secrets stay out of ops logs.
26. As a **developer**, I want tests that fail if a secret string appears in observability payloads, so that allowlists cannot silently grow.
27. As a **developer**, I want no new SaaS dependency, so that the personal/portfolio deploy stays simple.
28. As a **developer**, I want no new trace DB, so that we expand existing logs/events.
29. As a **Host**, I want the frontend unchanged for eval dimensions, so that scope stays backend/CI.
30. As a **developer**, I want `quality_score` behavior preserved for existing clients, so that we do not break the Vue app.
31. As a **developer**, I want Mock/`llm_fn` stubs for trace tests, so that CI needs no live 9router.
32. As a **developer**, I want gold fixtures independent of huge live PDFs, so that CI stays fast.
33. As a **developer**, I want the live `eval_reference_campaigns` matrix left optional/legacy, so that F5 does not depend on it.
34. As a **developer**, I want glossary terms in tickets/tests, so that language matches ADRs 0019–0020.
35. As a **developer**, I want Phase 2 Retrieval Weak policy untouched except for correlation fields, so that F5 does not reopen RAG ranking.
36. As a **developer**, I want Phase 3 hard gates unchanged in meaning, so that traces only observe them.
37. As a **developer**, I want Phase 4 Memory Brief behavior unchanged, so that F5 does not retune ranking.
38. As a **developer**, I want Sentry to remain optional, so that Turn Trace does not require Sentry.
39. As a **developer**, I want dc_source / mechanical decisions included when already available and safe, so that DC debugging stays possible.
40. As a **developer**, I want the five approved seams covered, so that Phase 5 acceptance is demonstrable.

## Implementation Decisions

### Scope and authority

- Implement **Phase 5 only**. Preserve Phases 1–4 contracts.
- No SaaS observability platforms (ADR 0019). No new vector/trace store table for bodies.
- No frontend work for layered dimensions or Turn Trace UI.
- Tokens recorded when available; monetary cost calculation deferred.

### Turn Trace (play / opening)

- Define a stable allowlist of safe fields for logs and persisted event observability.
- Ensure play-turn `gm_narration` observability includes `request_id` (parity with opening).
- Extend **Prompt Version** beyond Blueprint Brief alone: version/hash for prompt templates and context builders used on the turn; associate with the trace.
- Join retrieval telemetry (`chunk_ids`, scores, page ranges, `retrieval_weak` + reason) to the turn’s `request_id`.
- Keep redaction: no full prompts, sheet text, **GM Secret**, **Character-private knowledge** content.

### Job / generation Trace

- Emit safe structural traces for generation pipeline / Job completion: prompt/template versions, hard-gate outcomes/codes, latency/tokens when present.
- Do not log full manuscript, full Blueprint, or sheet dumps.

### Retrieval Gold Set

- Store labeled queries as fixtures (synthetic or small test index)—mechanics, lore, entities, missing-answer cases.
- Measure Precision@k, empty/no-evidence rate, and false-positive oriented checks in pytest.
- Do not require live gateway or large pinned PDFs for CI acceptance.

### Dimensional evaluation

- Reuse Phase 3 layered dimensions and existing continuity/memory/injection invariants as deterministic CI evaluations.
- LLM-as-judge is out of scope as a requirement.

### Regression pack

- Document one repeatable pytest selection: Phase 1–4 packs + Phase 5 Turn Trace smoke + Retrieval Gold Set.
- No new deploy pipeline required.

### Test seams (approved)

1. Turn Trace play/opening (versions + correlated retrieval; no secrets).
2. Job/generation Trace minimum.
3. Retrieval Gold Set + metrics in CI.
4. Documented regression pack F1–F4 + F5.
5. Non-leakage tests for traces/logs/events.

Prefer stubs/fixtures over live LLM.

## Testing Decisions

### What makes a good test

- Assert external observability contracts (fields present/absent; correlation; metrics numbers from fixtures).
- Assert absence of sensitive substrings in logged/persisted observability.
- Deterministic fixtures; do not weaken Phase 1–4 suites.

### What will be tested

- Play turn and opening emit Turn Trace fields including `request_id` and prompt/context versions.
- Retrieval chunk ids/scores/weakness appear under the same `request_id`.
- Sensitive bodies are absent from traces.
- Job/generation path records versions and hard-gate outcomes without full prose dumps.
- Gold set Precision@k / empty cases pass on fixtures.
- Documented regression pack runs green with stubs.
- Existing `quality_score` client contract is not broken.

### Prior art

- `gm_turn` / opening logs, `test_play_dc_observability`, `test_play_hardening`, typed retrieval telemetry tests, Phase 3 layered eval, Phase 3–4 regression packs, `scripts/eval_reference_campaigns.py` (legacy matrix only).

## Out of Scope

- Phase 6: hybrid search, reranker, OCR, Critic LLM, memory embeddings.
- Langfuse / LangSmith / mandatory OpenTelemetry.
- New durable store for full prompt bodies.
- Frontend for eval dimensions or Turn Trace viewer.
- Monetary cost tables / billing.
- Requiring live PDF gold matrix for CI.
- Calibrating `RAG_SCORE_FLOOR` as gospel (still observational until gold justifies it).
- Changing Retrieval Weak play policy beyond correlation/metadata.
- LLM-as-judge as the primary acceptance path.

## Further Notes

- Decisions locked in grill-with-docs Q1–Q17.
- Code facts at grill time: brief_version/sha256 exist; play `gm_narration` omits `request_id` while opening includes it; retrieval telemetry lacks `request_id`; no retrieval gold set; UI shows `quality_score` only; Sentry optional.
- Suggested next: `/to-tickets`, then `/implement-spec` from `main`.
- Tracker: this file; tickets under `.scratch/phase-5-observability-eval/issues/`.

## Review

Code review found Spec gaps: opening retrieval was not on the opening Turn Trace; play Prompt Version was the literal `"1"`; `dc_source` was missing from the allowlist when the decision was mechanical.

Fixed on `ticket/p5-review-fixes` (`b198f56`) and now on this integrate branch: opening `lookup_rules` joins `request_id` onto the opening Turn Trace and `gm_narration`; play and opening Prompt Versions are content hashes; mechanical `dc_source` is on the Turn Trace; `fold_call_usage`; retrieval projection; TTS `request_id`.

Deferred: dual `retrieval.typed` log lines are kept (live telemetry versus the projected record).

The Phase 5 regression pack was 261 tests green after the fixes. Status stays resolved.
