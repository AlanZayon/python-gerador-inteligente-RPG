# 02: Blueprint Brief on every GM turn

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** Every GM turn builds a deterministic, size-limited **Blueprint Brief** as the canonical play context (ADR 0011). The brief prioritizes the current manuscript session/scene and related **Planned Entity** entries, constraints, and active story elements; when linkage is weak it stays honestly thin without inventing relationships. Opening/hook material is an input/mode of this builder, not a parallel channel. **GM Secret** appears only in private GM context—never in player payloads, public events, or TTS/narration. Verifiable via what the Mock LLM receives and non-leakage tests.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Every GM turn includes a Blueprint Brief in the LLM-facing context
- [ ] Relevant planned entities for the current scene/session appear; unrelated bulk does not dominate
- [ ] Weak scene linkage yields a limited safe summary (no fabricated links)
- [ ] Brief ordering is deterministic and respects a configurable size budget
- [ ] GM Secret is absent from public/player/TTS paths
- [ ] Opening/hook is folded into the Brief builder (no dual parallel channel)
- [ ] Acceptance proven at the play-turn seam with Mock LLM
