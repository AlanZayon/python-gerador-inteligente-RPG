# 05: DC origin honesty + minimal turn observability

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** Keep dnd5e DC soft-fill for compatibility, but ensure `dc_source` stays truthful (`model` / `preset_scale` / `omitted` / initiative as applicable)—never presented as book/RAG-backed when it was not. `pending_check` continues to expose `dc_source` for future UI (no frontend work in this ticket). Each GM turn records safe observability: Blueprint Brief builder/template version or hash, brief size/estimate, and aggregated tool-validation accept/reject outcomes with functional reasons—without logging full briefs, **GM Secret**, sheets, or character-private memories.

**Blocked by:** 02 — Blueprint Brief on every GM turn

**Status:** ready-for-agent

- [ ] Soft-fill DC retains correct non-book `dc_source`
- [ ] `pending_check` still exposes `dc_source` on the backend contract
- [ ] Turn logs/events include brief version/hash and size signal
- [ ] Turn logs/events include aggregated tool validation outcomes
- [ ] Sensitive content (full brief, secrets, sheets, private memories) is not dumped into logs
- [ ] Acceptance proven at the play-turn seam (Roll Call + observable turn metadata)
