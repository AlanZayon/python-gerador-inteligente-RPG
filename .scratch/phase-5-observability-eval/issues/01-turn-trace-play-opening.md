# 01: Turn Trace for play/opening

**Parent:** Phase 5 — Observability, continuous evaluation, and regression (`.scratch/phase-5-observability-eval/spec.md`)

**What to build:** Play turns and session openings emit a safe **Turn Trace**: `request_id`, **Prompt Version** / context-builder versions (beyond Blueprint Brief alone), tools, latencies, and token counts when available. Persisted play `gm_narration` observability includes `request_id` (parity with opening). No full prompts, sheets, **GM Secret**, or **Character-private knowledge** text. Local logs/events only—no SaaS.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Play turn and opening expose Turn Trace fields including `request_id`
- [ ] Prompt/context-builder versions are present on the trace
- [ ] Play `gm_narration` observability includes `request_id`
- [ ] Tokens and latencies appear when available
- [ ] Sensitive bodies are absent from the trace allowlist
- [ ] Acceptance proven at the play/opening Turn Trace seam with stubs
