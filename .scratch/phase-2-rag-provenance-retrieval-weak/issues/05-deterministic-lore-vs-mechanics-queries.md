# 05: Deterministic lore vs mechanics queries

**Parent:** Phase 2 — RAG provenance, Retrieval Weak, and grounded play (`.scratch/phase-2-rag-provenance-retrieval-weak/spec.md`)

**What to build:** Play-side query construction uses deterministic templates/heuristics by intent (rules/mechanics, lore/setting, entity, procedure)—no LLM query expansion. Lore-oriented asks no longer collapse to mechanics-only query shapes. Observable via query string and/or tagged retrieval telemetry at the retrieval/play seams. Generation lane packing may inherit page metadata but is not the acceptance focus.

**Blocked by:** 03 — Typed retrieval + Retrieval Weak signal

**Status:** resolved

- [x] Intent categories exist for mechanics, lore, entity, and procedure
- [x] Query construction is deterministic (no LLM expansion)
- [x] Lore-oriented asks produce a distinct, non-mechanics-only query path
- [x] Behavior is verifiable at retrieval and/or play seams
- [x] No Phase 3 faithfulness gate sneaks in under “query”

## Answer

Play turns and `lookup_rules` build a deterministic query from the ask before `retrieve_typed`. Intent is `mechanics`, `lore`, `entity`, or `procedure`, chosen by word-boundary markers on the player's words (English and Portuguese). Lore and setting asks use a setting/lore template and do not take the mechanics preset or the "when to call for a roll" line. Entity and procedure asks use their own templates. Mechanics actions, including combat, keep the preset mechanics query. The same ask always produces the same string, and construction does not call an LLM. Category is passed into `retrieve_typed` and shows up in retrieval telemetry; the embedded query string is the template. GM weak-prompt behavior is unchanged. Generation packing is unchanged.

Acceptance is `tests/test_play_query_intent.py`.

Commit: `a2706abbf97897eb157df5e08dde4fb3c0427029`
Integrate tip `4dc22273be2d96de93b363f86709d46e3a8f0066` was already contained; merge was already up to date.
