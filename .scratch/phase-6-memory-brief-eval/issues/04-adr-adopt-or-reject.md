# 04: ADR adopt/reject drafted from harness numbers

**What to build:** A short new ADR that records the measured lexical-vs-embedding **Memory Brief** comparison (problem, baseline, alternatives, expected benefit, latency/ops cost, maintenance impact, decision adopt|reject, rollback), using numbers from the gold harness. ADR 0017 gains a pointer to this successor. The draft may recommend adopt or reject; a human must confirm before the ADR is treated as the project decision. Even if the recommendation is adopt, this ticket does **not** wire embedding ranking into play—that remains a follow-up implementation.

**Blocked by:** 02 — Embedding eval ranker + lexical-vs-embedding comparison

**Status:** ready-for-human

- [x] New ADR includes §13.6 fields and cites harness metrics (uncapped primary; ablations and latency noted)
- [x] Decision is explicitly adopt or reject for embedding-ranked **Memory Brief** in production
- [x] ADR 0017 points at the successor without rewriting the original lexical-first rationale away
- [x] No GM turn/opening embedding wiring lands under this ticket
- [ ] Human confirmation of the decision is recorded (comment on the ticket or ADR status) before treat-as-final

## Answer

Draft ADR: `docs/adr/0021-adopt-embedding-ranked-memory-brief.md` at `2826abefbb2c5c10e315d2c239747b4d4a1a4741`. Recommended decision: **adopt** an embedding-ranked **Memory Brief** on the uncapped pool (recall@5 and recall@12 1.0 versus lexical 0.8). Status in the ADR is **proposed**. A human must confirm before this draft is treated as final; do not mark the ticket resolved or the ADR accepted until that confirmation. Play, opening, and Turn Trace stay on lexical selection.

The authorization numbers are the uncapped pool. The whole recall gap is `sunstone-paraphrase`, which embedding recovers and lexical misses. Gold-only lifts lexical recall to 1.0 as well, so that ablation is not the authorizing figure. Chronological top-50 drops `mem-sunstone` before ranking, and both rankers stay at recall 0.8. Privacy negatives are empty for both rankers. Latency is recorded as `latency_seconds` and is not a CI wall-clock gate. ADR 0017 keeps its lexical-first paragraph and points at 0021.

Claim commit: `42bd7dcfbdc8fdf0b6bd0ac7c7a6178d41314de7`
Draft commit: `2826abefbb2c5c10e315d2c239747b4d4a1a4741`
