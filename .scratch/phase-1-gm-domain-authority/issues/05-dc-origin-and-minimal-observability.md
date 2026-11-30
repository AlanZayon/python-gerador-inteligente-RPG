# 05: DC origin honesty + minimal turn observability

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** Keep dnd5e DC soft-fill for compatibility, but ensure `dc_source` stays truthful (`model` / `preset_scale` / `omitted` / initiative as applicable)—never presented as book/RAG-backed when it was not. `pending_check` continues to expose `dc_source` for future UI (no frontend work in this ticket). Each GM turn records safe observability: Blueprint Brief builder/template version or hash, brief size/estimate, and aggregated tool-validation accept/reject outcomes with functional reasons—without logging full briefs, **GM Secret**, sheets, or character-private memories.

**Blocked by:** 02 — Blueprint Brief on every GM turn

**Status:** resolved

- [x] Soft-fill DC retains correct non-book `dc_source`
- [x] `pending_check` still exposes `dc_source` on the backend contract
- [x] Turn logs/events include brief version/hash and size signal
- [x] Turn logs/events include aggregated tool validation outcomes
- [x] Sensitive content (full brief, secrets, sheets, private memories) is not dumped into logs
- [x] Acceptance proven at the play-turn seam (Roll Call + observable turn metadata)

## Answer

dnd5e soft-fill still supplies DC 15 when the model omits one. A successful rules lookup does not relabel that origin: `pending_check.dc_source` stays `preset_scale`. A model-supplied DC stays `model`, a generic preset stays `omitted` with no invented DC, and an initiative Roll Call stays `initiative` with DC cleared. The same `dc_source` is on the persisted `roll_requested` event. No frontend change.

Each GM flight records safe turn metadata on the returned observability, the `gm_narration` event, and the `gm_turn` log line: Blueprint Brief builder version `1`, a sha256 of the canonical brief, its character size, a token estimate (characters rounded up to a multiple of 4), and aggregated tool validation (`accepted` / `rejected` plus each tool's `error` code). The record does not include tool arguments, the brief body, **GM Secret**, character sheets, or character-private memories.

Proven at `submit_player_action` with a Mock LLM in `tests/test_play_dc_observability.py`.

Commits: `023b19ae92c6656c1ac004d00988d1cb652e0f18` (metadata) and `1b52de79c780ae816774a50111d10c5031b6c777` (log capture after Alembic).
Merged integrate tip: `44dcdb316cdc24b23fcfdf190537d8a058de22a8` as `3319b48a523a29d4c97a0f3a2f17cf143ecc2a8c`.
Pytest after that merge: 294 passed, 1 skipped.
