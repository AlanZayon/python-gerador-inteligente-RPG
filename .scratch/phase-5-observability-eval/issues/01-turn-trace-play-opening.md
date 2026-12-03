# 01: Turn Trace for play/opening

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Play turns and session openings emit a safe **Turn Trace**: `request_id`, **Prompt Version** / context-builder versions (beyond Blueprint Brief alone), tools, latencies, and token counts when available. Persisted play `gm_narration` observability includes `request_id` (parity with opening). No full prompts, sheets, **GM Secret**, or **Character-private knowledge** text. Local logs/events only—no SaaS.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Play turn and opening expose Turn Trace fields including `request_id`
- [x] Prompt/context-builder versions are present on the trace
- [x] Play `gm_narration` observability includes `request_id`
- [x] Tokens and latencies appear when available
- [x] Sensitive bodies are absent from the trace allowlist
- [x] Acceptance proven at the play/opening Turn Trace seam with stubs

## Answer

Play turns and session openings emit a safe Turn Trace through `build_turn_trace` and `project_turn_trace`. The allowlist carries `request_id`, purpose, provider and model, latency, token counts when the model reports them, Blueprint Brief metadata, `prompt_version`, `memory_brief_version`, and `rules_context_version` on live turns, plus redacted tool validation. Persisted `gm_narration` observability on both the play turn and the opening is that same projection, so play narration now includes `request_id`. Full prompts, sheets, GM Secret, and Character-private knowledge stay off the allowlist. Logs stay local. `tests/test_turn_trace.py`: 2 passed.

Ticket commit: `a1c53546e860212bd89603be7792b44fa5ec0b9f`
Merge commit: `e57a928354f0d9a132cdbec94f98cc42283cf092`
