# 04: ADR adopt/reject drafted from harness numbers

**What to build:** A short new ADR that records the measured lexical-vs-embedding **Memory Brief** comparison (problem, baseline, alternatives, expected benefit, latency/ops cost, maintenance impact, decision adopt|reject, rollback), using numbers from the gold harness. ADR 0017 gains a pointer to this successor. The draft may recommend adopt or reject; a human must confirm before the ADR is treated as the project decision. Even if the recommendation is adopt, this ticket does **not** wire embedding ranking into play—that remains a follow-up implementation.

**Blocked by:** 02 — Embedding eval ranker + lexical-vs-embedding comparison

**Status:** resolved

- [x] New ADR includes §13.6 fields and cites harness metrics (uncapped primary; ablations and latency noted)
- [x] Decision is explicitly adopt or reject for embedding-ranked **Memory Brief** in production
- [x] ADR 0017 points at the successor without rewriting the original lexical-first rationale away
- [x] No GM turn/opening embedding wiring lands under this ticket
- [x] Human confirmation of the decision is recorded (comment on the ticket or ADR status) before treat-as-final

## Answer

ADR `docs/adr/0021-adopt-embedding-ranked-memory-brief.md` records **adopt** for a follow-up implementation. Human confirmed 2026-12-03 (land Phase 5+6 on `main` after code review). Production stays lexical until a separate wiring ticket; ADR 0017 clarifies that acceptance of 0021 alone does not change runtime.

Draft commit: `2826abefbb2c5c10e315d2c239747b4d4a1a4741`
Confirmation / review-fix commit: (this resolve)
