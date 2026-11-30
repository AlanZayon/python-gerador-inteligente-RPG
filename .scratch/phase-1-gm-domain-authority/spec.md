# Phase 1 — GM domain authority & Campaign Blueprint integrity

**Status:** ready-for-agent  
**Feature slug:** `phase-1-gm-domain-authority`  
**Roadmap:** `docs/ai/implementation-roadmap.md` (Phase 1 only)  
**Baseline:** `docs/ai/baseline.md`  
**ADRs:** 0002, 0009, 0010, 0011  
**Glossary:** root `GLOSSARY.md`

---

## Problem Statement

When players play a generated campaign, the Game Master often narrates and mutates the world without enough of the planned **Campaign Blueprint** in context, and without the backend enforcing that proposed changes stay inside the planned domain. Improvised names can become canonical **Campaign State**, mechanical fields like HP can be changed through generic patches, Jobs can look “done” without a valid Blueprint, and soft-filled DCs can look like they came from the book. Hosts and players cannot trust that play follows the plan, that invalid tool calls fail cleanly, or that generation failures are explicit.

## Solution

Make the backend the authority for planned narrative facts and mechanical mutations during play, and make Job completion require a valid **Campaign Blueprint**.

Concretely:

1. Every GM turn receives a deterministic **Blueprint Brief** (canonical play context builder; opening material is an input/mode of that builder, not a parallel channel).
2. An **Entity Registry** of **Planned Entity** names (normalized) validates play mutations; unknown or ambiguous names are rejected. Phase 1 is **reject-only** for new entities (no **Dynamic Entity** create flows yet). Narration may still improvise color.
3. GM tools validate patches server-side (allowlists, types, mechanical deny-list, quest/event/memory rules) and return structured errors without partial writes.
4. A Job only reaches `completed` with a valid normalized Blueprint (fail-closed); partial manuscript may remain for debug but cannot seed a **Campaign**.
5. DC soft-fill for compatibility remains, but origin stays explicit (`dc_source`); never pretend book/RAG origin. No frontend change required in this phase.
6. Minimal safe observability: brief version/hash, size signals, aggregated tool-validation outcomes—no secrets, full brief dumps, sheets, or private memories in logs.

## User Stories

1. As a **Player**, I want the GM to know the planned scene’s NPCs and locations, so that play stays consistent with the campaign we generated.
2. As a **Player**, I want invented places not to become permanent world facts just because the GM named them, so that the table does not drift from the plan.
3. As a **Player**, I want my Character’s HP to change only through proper combat/harm tools, so that narrative patches cannot cheat or desync the fight.
4. As a **Player**, I want Roll Call to still work as today (confirm then server RNG), so that my agency over checks is preserved.
5. As a **Player**, I want combat initiative gates to keep working, so that attacks before initiative stay blocked.
6. As a **Player**, I want not to hear or see **GM Secret** content, so that spoilers stay with the GM.
7. As a **Player**, I want private Character knowledge not to leak into public narration, so that other seats do not learn my secrets.
8. As a **Host**, I want generation to fail clearly when no valid Blueprint exists, so that I do not think a Job is playable when it is not.
9. As a **Host**, I want `create_campaign_from_job` to keep rejecting Jobs without Blueprint, so that broken Jobs never become **Campaign**s.
10. As a **Host**, I want old Jobs that already completed without Blueprint to remain historically untouched, so that we do not rewrite past records.
11. As a **Host**, I want a playable Campaign seeded only from a completed Job with Blueprint, so that lobby and play start from a real plan.
12. As the **Game Master Runtime**, I want a size-limited **Blueprint Brief** for the current turn, so that the LLM gets relevant plan facts without the full document.
13. As the **Game Master Runtime**, I want the brief to prefer entities tied to the current manuscript session/scene and state, so that context matches what is happening now.
14. As the **Game Master Runtime**, when scene linkage is weak, I want an honestly thin safe summary, so that we do not fabricate relationships.
15. As the **Game Master Runtime**, I want brief ordering to be deterministic, so that tests and replays are stable.
16. As the **Game Master Runtime**, I want opening/hook material folded into the Brief builder, so that live turns are not missing context that opening once had.
17. As the **Game Master Runtime**, I want **GM Secret** only in private GM context, so that TTS, public events, and player payloads never receive it.
18. As the **Game Master Runtime**, I want tool rejections to return a stable structured error, so that the model can recover without crashing the session.
19. As the **Game Master Runtime**, I want a rejected tool not to leave partial state writes, so that Campaign State stays consistent.
20. As the **Game Master Runtime**, I want the turn to continue after a single invalid tool when the runtime already allows that, so that one bad call does not kill the WebSocket.
21. As the **backend**, I want an **Entity Registry** derived from the Blueprint, so that membership of planned NPCs, locations, factions, fronts, and mysteries is deterministic.
22. As the **backend**, I want name normalization (trim, casefold/lower, collapse whitespace) without fuzzy matching, so that identity rules are predictable.
23. As the **backend**, I want ambiguous or colliding normalized names to fail closed, so that we never silently pick the wrong entity.
24. As the **backend**, I want `update_world_state` location and npc_flags references validated against the registry, so that unknown entities cannot become canonical via patch.
25. As the **backend**, I want `update_character` limited to a conservative narrative allowlist and to deny mechanical fields (including hp/max_hp), so that mechanics stay on dedicated tools.
26. As the **backend**, I want `update_quest` to accept only minimal structural fields without inventing a full quest state machine, so that we harden without over-modeling.
27. As the **backend**, I want `create_event` types restricted to an explicit allowlist, so that free-form event types cannot smuggle arbitrary semantics.
28. As the **backend**, I want `write_memory` to keep existing scopes and claim checks and to enforce a configurable text size cap, so that memory writes stay bounded in Phase 1.
29. As the **backend**, I want richer memory classification and Blueprint anti-contradiction checks deferred, so that Phase 4 owns continuity semantics.
30. As the **backend**, I want DC soft-fill for dnd5e preset compatibility to remain, so that Roll Calls still get a DC when the model omits one.
31. As the **backend**, I want `dc_source` to remain accurate (`model`, `preset_scale`, `omitted`, initiative, etc.), so that nobody treats soft-fill as book evidence.
32. As the **backend**, I want the API/`pending_check` contract to keep exposing `dc_source`, so that a future UI can show origin without another backend redesign.
33. As a **developer**, I want Mock LLM tests to remain the default proof of play behavior, so that Phase 1 does not depend on live LLM flakiness.
34. As a **developer**, I want regression coverage for combat, Roll Call, claims, and state to keep passing, so that reliability work does not break the table.
35. As a **developer**, I want new tests for unknown entities, invalid mutations, secret non-leakage, and Jobs without Blueprint, so that Phase 1 acceptance is demonstrable.
36. As a **developer**, I want minimal observability fields on GM turns (brief version/hash, size, validation aggregates), so that before/after behavior can be compared safely.
37. As a **developer**, I want not to log full briefs, secrets, sheets, or private memories, so that debugging does not become a privacy incident.
38. As a **developer**, I want glossary terms (**Blueprint Brief**, **Planned Entity**, **Dynamic Entity**, **Entity Registry**, **GM Secret**) used consistently, so that tickets and code review stay aligned.
39. As a **Host**, I want generation pipeline retries not to mark success without Blueprint, so that fallback paths cannot lie about readiness.
40. As a **Player**, I want the GM to still be able to narrate atmospheric improvisation, so that play does not become a rigid script reading.
41. As the **Game Master Runtime**, I want MAX_TOOL_ROUNDS and single-GM tool-calling architecture preserved, so that we do not expand into multi-agent in this phase.
42. As a **developer**, I want no new vector database, LangChain, or microservice split in this phase, so that scope stays reversible and local.
43. As a **Host**, I want frontend changes only if a backend contract truly requires them—and this phase should not require them—so that `pdf-translate-vue` stays untouched for Phase 1.
44. As a **developer**, I want character field allowlist details chosen conservatively at implementation time under the mechanical-deny principle, so that we do not bikeshed names in the spec.
45. As a **developer**, I want event-type allowlist seeded from types already used by runtime/tests/mock, so that legitimate flows keep working.
46. As the **backend**, I want quest_id not required to exist on the Blueprint registry in Phase 1, so that we do not invent Blueprint quest identity prematurely.
47. As a **Host**, I want failed Jobs to surface an explicit functional error code/reason related to missing/invalid Blueprint, so that support and UI can explain what happened.
48. As a **developer**, I want Phase 0 baseline gaps (R-02, R-05, R-06, R-07, R-12 partial) addressed by this phase’s acceptance, so that the regression matrix moves forward deliberately.

## Implementation Decisions

### Scope and authority

- Implement **Phase 1 only** of the reliability roadmap. Backend remains authority for state, RNG, permissions, and persistence; the LLM only proposes.
- Respect ADRs: Job `completed` requires valid **Campaign Blueprint** (0009); improvisation is not canonical without authorized create (0010); **Blueprint Brief** is the canonical GM play context (0011); Blueprint ≠ Campaign State (0002).
- Phase 1 Dynamic Entity policy: **reject-only** (no authorized create tools yet).

### Blueprint Brief

- Add a deterministic Brief builder used on every GM turn.
- Inputs: loaded Blueprint, Campaign State, current manuscript session/scene signals, and opening/hook material as builder input/mode—not a second parallel prompt channel.
- Outputs: serializable brief structure suitable for the LLM message payload, plus a private GM section for **GM Secret**.
- Selection: prefer entities linked to current session/scene/state; if linkage is weak, emit a limited safe summary without inventing relationships; never dump the entire Blueprint.
- Enforce a configurable size budget; keep ordering deterministic.
- Never place **GM Secret** into player payloads, public events, or TTS/narration paths.

### Entity Registry

- Derive registry from the normalized Blueprint for: NPCs, locations, factions, fronts, mysteries.
- Identity in Phase 1: **normalized names** (no Blueprint UUID migration).
- Normalization: trim, casefold/lower, collapse internal whitespace; no fuzzy match.
- Collision or ambiguous reference → structured rejection.
- Reuse generation-era name inventory concepts where they already match; wire them into play validation (today they are generation-only).

### Tool / patch validation

- Validate server-side before persistence for world/character/quest/memory/event mutators used by the GM.
- `update_world_state`: keep today’s top-level field allowlist spirit; validate entity references in location/npc_flags against the registry; reject unknown entities.
- `update_character`: conservative narrative allowlist; deny mechanical fields handled by dedicated tools (at least hp/max_hp; initiative remains combat-only).
- `update_quest`: minimal structural validation (non-empty quest_id, object fields, small allowlist such as progress/notes/status if used); no full status state machine; do not require quest_id ∈ Blueprint registry in Phase 1.
- `create_event`: explicit type allowlist based on types already exercised by system/tests/mock; reject unknown types.
- `write_memory`: keep scopes and claim rules; add configurable max text length; reject empty content; defer rich typing/anti-contradiction to Phase 4.
- Mechanical mutations (harm/heal/dice/combat) stay on existing mechanical tools.
- On validation failure: structured error (`code` + short functional message), no partial write for that tool; do not tear down the whole session solely because one tool failed.

### Job fail-closed

- Terminal success (`completed`) requires a valid normalized Blueprint on the Job.
- Paths that today can finish manuscript-only (including fallback-full without seed) must fail explicitly instead of succeeding.
- Partial manuscript may be retained for debugging.
- Do not bulk-rewrite historical Jobs already marked `completed` without Blueprint; create-campaign gate remains.
- Optional audit scripts are out of this spec’s delivery.

### DC origin

- Preserve dnd5e soft-fill via preset scale for compatibility.
- Keep `dc_source` truthful; never label soft-fill as book/RAG-backed.
- No required `pdf-translate-vue` changes; ensure backend contract continues to expose `dc_source` on pending Roll Call.

### Observability (minimal)

- Record safe turn metadata: brief builder/template version or hash, brief size/token estimate, aggregated tool validation accept/reject with functional reasons.
- Do not persist full brief contents, **GM Secret**, sheets, or character-private memories in logs.

### Compatibility and non-goals for structure

- Prefer evolving existing GM runtime, tools, schema normalization, pipeline, and Mock LLM test patterns over rewrites.
- No Alembic/schema migration required unless implementation discovers a true persistence need; prefer in-process validation and existing JSON fields first.
- No multi-agent, no new vector store, no LangChain, no microservice split, no frontend work in this phase.

### Test seams (approved)

1. **Play turn** via `submit_player_action` with Mock LLM — primary acceptance surface for Brief, registry rejections, patch rules, secrets, Roll Call `dc_source`, and safe obs signals.
2. **Job → Campaign** via pipeline/job completion behavior and `create_campaign_from_job` — acceptance surface for fail-closed Blueprint completion.

## Testing Decisions

### What makes a good test here

- Assert **external behavior** at the approved seams: what context the Mock LLM receives, whether Campaign State changed, what tool results/errors returned, Job status/Blueprint presence, and create-campaign outcomes.
- Prefer Mock LLM and existing play fixtures over live gateway calls.
- Cover positive paths (valid planned entity updates still work) and negative/limit paths (unknown entity, ambiguous name, mechanical field via generic patch, oversized memory, unknown event type, Job without Blueprint).
- Do not remove or weaken existing combat/Roll Call/memory privacy tests to get green.
- Do not treat internal helper unit tests as a substitute for seam-level acceptance, though pure helpers may support them.

### What will be tested

- GM turn behavior with Blueprint-rich campaigns (Brief contains relevant planned entities; omits unrelated bulk; keeps secrets private).
- Registry rejection and non-persistence for unknown/ambiguous entities on world patches.
- Character/quest/event/memory validation rules listed above.
- Regression: Roll Call, combat initiative/harm paths, claim checks, memory privacy scrub.
- Job completion fail-closed and create-campaign `missing_blueprint` behavior for new terminal paths.
- Observability fields present without sensitive payloads (as far as test harness can observe).

### Prior art

- Play/GM: existing play GM, combat, roll call, memory, hardening, opening brief, create-campaign, and mechanics-profile tests.
- Generation: campaign pipeline, jobs blueprint, and campaign schema tests (including fallback-full and name registry generation meta).
- Baseline matrix IDs R-02, R-05, R-06, R-07, R-08, R-09, R-12 / E2E-01 in `docs/ai/baseline.md` guide which gaps this phase should move from gap→covered/partial→covered.

## Out of Scope

- Phase 2: page provenance, retrieval score floors / `retrieval_weak`, lore query expansion, FAISS replacement, hybrid search, reranker.
- Phase 3: generation faithfulness gates, prompt-injection hardening for PDFs/sheets, padding policy beyond what Job fail-closed needs, structured-output provider features.
- Phase 4: semantic/lexical memory ranking beyond current chronological behavior; memory fact/hypothesis classification; Blueprint contradiction engines.
- Phase 5–6: gold sets, SaaS tracing, OCR/tables, Critic LLM, embeddings for memory.
- Authorized **Dynamic Entity** create flows (post–Phase 1).
- Migrating Blueprint entities to stable UUIDs.
- Frontend Roll Call UI showing `dc_source`.
- Bulk migration of historical Jobs’ statuses.
- Wide refactors unrelated to Phase 1 acceptance.
- Changing MAX_TOOL_ROUNDS, replacing Mock LLM as primary test authority, or introducing multi-agent orchestration.

## Further Notes

- Product decisions were locked in a grill-with-docs session (Q1–Q29); do not reopen F2–F6 policy here.
- Code remains source of truth where it already diverges from older audit text—notably `dc_source` already exists; Brief and play-side registry wiring do not.
- Knobs left to implementation under locked principles: exact Brief size default, exact character narrative allowlist members, exact event-type allowlist membership, exact memory max length default (configurable).
- Suggested next skill: `/to-tickets` against this spec, then `/implement-spec` (or per-ticket implement) on the resulting graph.
- Tracker location: this file is the spec; tickets belong under `.scratch/phase-1-gm-domain-authority/issues/`.
