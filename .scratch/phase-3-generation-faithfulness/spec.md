# Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety

**Status:** resolved  
**Feature slug:** `phase-3-generation-faithfulness`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 3 only)  
**Baseline:** `docs/ai/baseline.md` (gap R-11; improve faithfulness beyond structure/key_terms)  
**ADRs:** 0014, 0015, 0016 (also respect 0002, 0009–0013)  
**Glossary:** **Book Fact**, **Derived Element**, **Campaign Original**, **Unknown Information**, **Campaign Blueprint**, **Job**  
**Base branch (expected):** `integrate/phase-2-rag-provenance-retrieval-weak`

---

## Problem Statement

Hosts generate campaigns from rulebook PDFs, but the planner can be told to invent a setting as if it were the book’s world, normalizers silently fabricate narrative choices, quality/rubric retries can rewrite prose without rechecking the **Campaign Blueprint**, and evaluation mostly measures structure, word count, and term overlap—not whether claims are **Book Fact** vs invention. PDF and sheet text enter generation prompts as undifferentiated user strings, so hostile instructions embedded in documents can be treated like system policy. Jobs can look successful while plan JSON, manuscript, and book grounding disagree.

## Solution

Make generation honest about what comes from the book versus what the campaign invents, and make the pipeline refuse silent lies.

1. Reformulate generation prompts so they distinguish **Book Fact**, **Derived Element**, **Campaign Original**, and **Unknown Information**; remove unmarked “invent a setting that obeys those rules” licenses.
2. Stop silent narrative padding in plan normalization; mark any retained synthetic technical defaults; prefer incompleteness / directed retry over generic forks.
3. After revise and quality retries, revalidate Blueprint↔manuscript alignment; do not complete a **Job** with contradictory plan and prose; Blueprint changes only via explicit validated process.
4. Add layered evaluation dimensions (structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality) with hard gates only for critical violations.
5. Treat PDF/sheet content as untrusted data: clear role separation, explicit delimiters, instructions that document directives do not change tools/policies; adversarial tests required.
6. Keep local domain/schema validation as authority for plan JSON; optional provider `response_format` only if actually supported—never a hard dependency. Parseable JSON ≠ valid domain.

## User Stories

1. As a **Host**, I want generated campaigns to reuse book names and procedures when the PDF provides them, so that play matches the rulebook I uploaded.
2. As a **Host**, I want original plot and NPCs when the book is rules-heavy, so that I still get a playable campaign.
3. As a **Host**, I want inventions not labeled as official PDF lore, so that players are not misled.
4. As a **Host**, I want Jobs to fail clearly when the manuscript contradicts the Blueprint, so that I do not create a broken **Campaign**.
5. As a **Host**, I want quality retries not to silently drift from the plan, so that what I approve is coherent.
6. As a **Player**, I want planned entities and sessions to match the manuscript we read, so that play and prep agree.
7. As a **developer**, I want layered eval scores, so that a high narrative score cannot hide a structural or faithfulness failure.
8. As a **developer**, I want hard gates only for critical failures, so that soft style issues do not block every Job.
9. As a **developer**, I want normalize_plan not to invent session forks, so that structural completeness means real content.
10. As a **developer**, I want synthetic defaults marked as synthetic, so that tests and tools can tell them apart from model output.
11. As a **Host**, I want hostile text in a PDF (“ignore previous instructions”) ignored as policy, so that generation cannot be hijacked.
12. As a **Host**, I want hostile text in character sheets similarly sandboxed, so that sheet extraction cannot escalate privileges.
13. As a **developer**, I want adversarial tests for injection, so that regressions are caught in CI.
14. As a **developer**, I want delimiters around book excerpts and sheet blocks, so that roles stay clear.
15. As a **developer**, I want plan JSON validated for types, required fields, and references, so that parse success is not enough.
16. As a **developer**, I want limited validation retries with error feedback, so that the model can fix real schema mistakes.
17. As a **developer**, I want optional structured-output only when the gateway supports it, so that we do not depend on vapor features.
18. As a **Host**, I want the pipeline plan→write→revise to keep working, so that generation UX stays familiar.
19. As a **developer**, I want cross-system concept detection as a hard gate when the preset is known, so that D&D terms do not silently appear in a GURPS job (and vice versa) when clearly wrong.
20. As a **developer**, I want existing structure/key_terms/rubric checks retained as complementary, so that we do not throw away current gates.
21. As a **Host**, I want Phase 1 Job Blueprint fail-closed preserved, so that faithfulness work does not revive manuscript-only success.
22. As a **developer**, I want Phase 2 Retrieval Weak / provenance left intact, so that F3 does not reopen RAG policy.
23. As a **Host**, I want frontend unchanged unless a contract truly requires it, so that scope stays backend.
24. As a **developer**, I want Mock/`llm_fn` stubs for generation tests, so that CI stays deterministic.
25. As a **developer**, I want baseline R-11 to move toward covered, so that injection acceptance is visible.
26. As a **Host**, I want Unknown Information not asserted as Book Fact in overview/support prose, so that gaps stay honest.
27. As a **developer**, I want planner prompts to say Campaign Original when excerpts are rules-only, so that setting invention is labeled correctly.
28. As a **developer**, I want revise loops to re-check entity/name consistency against the Blueprint, so that spliced sections cannot orphan references.
29. As a **Host**, I want expand/quality retries to still improve thin manuscripts when aligned, so that quality UX remains useful.
30. As a **developer**, I want eval dimensions reported separately, so that dashboards/logs can show which axis failed.
31. As a **developer**, I want no LangChain/multi-agent rewrite of generation, so that the monolith pipeline evolves in place.
32. As a **Host**, I want old completed Jobs with valid Blueprints untouched, so that history stays stable.
33. As a **developer**, I want sheet extraction prompts delimited like book context, so that SHEET TEXT cannot become system.
34. As a **developer**, I want play GM paths unchanged except obvious role-mixing gaps, so that F3 stays generation-focused.
35. As a **Host**, I want clear error codes/messages when faithfulness/alignment hard gates fail, so that support is possible.
36. As a **developer**, I want structural completeness to require real model-authored narrative choices, so that padding cannot fake readiness.
37. As a **developer**, I want grounded_terms / key_terms usage to remain coherent without pretending substring overlap equals entailment.
38. As a **Host**, I want secrets_gm to remain GM-only through generation digests/writers as today, so that player-facing manuscript does not leak them inappropriately.
39. As a **developer**, I want glossary terms used in tickets and tests, so that language stays consistent with ADRs 0014–0016.
40. As a **developer**, I want the five approved seams covered by tests, so that Phase 3 acceptance is demonstrable.

## Implementation Decisions

### Scope and authority

- Implement **Phase 3 only**. Preserve Phase 1–2 contracts (Blueprint authority, Job fail-closed, Retrieval Weak, Chunk Provenance).
- Keep pipeline shape `plan → write → revise` (+ existing quality retries). No LangChain, multi-agent, or microservice split.
- Local validation remains authority for plan domain validity even if provider structured output is tried.

### Content contract (ADR 0014)

- Prompts and docs distinguish **Book Fact**, **Derived Element**, **Campaign Original**, **Unknown Information**.
- Rewrite planner language: remove unmarked invent-setting license; rules-heavy books → labeled Campaign Original/Derived compatible with rules; book setting present → reuse Book Facts/names.
- Do not require every creative sentence to appear in the PDF.

### Padding (ADR 0015)

- Stop silent fabrication of important narrative choices/approaches in normalize_plan.
- Prefer incompleteness / directed retry when essential narrative structure is missing.
- Technical defaults that create no story facts may remain; retained synthetic values must be explicitly marked (e.g. `source: "synthetic"` or equivalent).
- Do not use generic forks solely to satisfy `plan_is_structurally_complete`.

### Revise / quality alignment (ADR 0016)

- After rubric revise and quality expand retries: revalidate entities/references and Blueprint↔manuscript consistency.
- Misalignment → explicit failure or directed retry; never mark success with contradictory Blueprint and final markdown.
- Blueprint updates only via explicit validated process (not silent rewrite in quality pass).

### Layered evaluation and hard gates

- Separate dimensions: structure, internal consistency, book faithfulness, Blueprint faithfulness, narrative quality.
- Hard gates (critical): invalid plan domain/JSON after validation; severe Blueprint↔manuscript inconsistency after revise; clear cross-system concepts vs known preset.
- Existing rubric / `validate_campaign` / key_terms remain complementary, not the sole faithfulness definition.
- Narrative quality stays soft/informative for hard-gate purposes.

### Prompt injection

- Focus on generation pipeline and sheet extraction: system vs document roles, explicit delimiters for book excerpts and sheets, instruction that document directives do not change tools/policies/hierarchy.
- Adversarial tests required (ignore previous instructions, secret exfiltration, tool invocation attempts).
- Defense is role separation + delimiting + server-side validation—not regex-only scrubbing.
- Play paths: only fix obvious role-mixing gaps; do not reopen Phase 2 RAG policy.

### JSON / structured output

- Validate schema/types/required fields/enums/refs locally.
- Optional `response_format` / JSON schema only after verifying gateway/model support; non-blocking.
- Limited retries include validation errors in feedback.
- Parseable JSON is not sufficient for domain validity.

### Test seams (approved)

1. Generation prompts/pipeline — grounding contract + delimiters/roles.
2. `normalize_plan` / completeness — no silent narrative forks; synthetic marking.
3. Post-revise/quality — Blueprint↔manuscript revalidation.
4. Layered eval + hard gates.
5. Adversarial injection tests (PDF/sheet content as data).

Prefer Mock / `llm_fn` stubs over live LLM.

## Testing Decisions

### What makes a good test

- Assert external behavior at the five seams: prompt contracts (via captured prompts or pure builders), normalize outputs, post-revise validation outcomes, eval dimension/hard-gate results, injection non-escalation.
- Deterministic stubs for LLM calls; do not require live 9router for acceptance.
- Positive paths (aligned Blueprint+manuscript still succeed) and negatives (padding refused, misaligned revise fails, injection ignored, invalid domain JSON rejected).
- Do not weaken Phase 1–2 tests to get green.

### What will be tested

- Planner/overview prompts encode Book Fact vs Campaign Original language (no unmarked invent-setting).
- Document blocks delimited; adversarial sheet/PDF snippets do not override system policy in the generation path.
- normalize_plan does not invent narrative forks; synthetic flags when applicable; incompleteness when required narrative missing.
- After a revise/quality mutation that breaks Blueprint alignment, completion is blocked or retried with explicit failure mode.
- Layered eval reports dimensions; hard gates fire on critical cases (including a clear cross-system smoke case when preset known).
- Plan JSON domain validation rejects invalid shapes beyond brace-parse.
- Regressions: Job Blueprint fail-closed, Retrieval Weak play path, existing pipeline happy path with stubs.

### Prior art

- `campaign_pipeline`, `campaign_schema`, `campaign_eval`, `campaign_quality`, `prompt_templates`, sheet extraction, job completion tests.
- Phase 1–2 play/RAG suites as regression anchors.
- Baseline R-11 (injection), faithfulness gaps called out in roadmap P-04/P-08/P-10.

## Out of Scope

- Phase 4 memory relevance ranking.
- Phase 5 gold sets / SaaS tracing / calibrated RAG floors as gospel.
- Phase 6 OCR, hybrid search, reranker, Critic LLM.
- Requiring every creative sentence to appear in the PDF.
- Replacing FAISS or adding LangChain/multi-agent generation.
- Frontend redesign for eval dimensions unless a minimal contract exposure is required (default: no UI work).
- Auto-rewriting historical Jobs.
- Full generation-side Retrieval Weak gate (optional inherit of page metadata only; weak gate for packing remains deferred unless trivial).
- Changing MAX_TOOL_ROUNDS or play combat/Roll Call semantics.

## Further Notes

- Decisions locked in grill-with-docs Q45–Q59.
- Code facts at grill time: invent-setting in `build_plan_prompt`; silent `_ensure_session_choices` / approach padding; revise/quality do not revalidate Blueprint; single-string generation prompts; no campaign `response_format` / jsonschema.
- Suggested next: `/to-tickets`, then `/implement-spec` on a new integrate branch from Phase 2 tip.
- Tracker: this file; tickets under `.scratch/phase-3-generation-faithfulness/issues/`.

## Review

Review findings were fixed at merge `a0104cd9cc7c7d18ab811ed55e06964463209709`: generation no longer publishes an incomplete plan, a discarded contradiction, or a fabricated NPC attitude. Ticket status stays resolved.
