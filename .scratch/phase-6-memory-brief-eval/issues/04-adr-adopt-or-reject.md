# 04: ADR adopt/reject drafted from harness numbers

**What to build:** A short new ADR that records the measured lexical-vs-embedding **Memory Brief** comparison (problem, baseline, alternatives, expected benefit, latency/ops cost, maintenance impact, decision adopt|reject, rollback), using numbers from the gold harness. ADR 0017 gains a pointer to this successor. The draft may recommend adopt or reject; a human must confirm before the ADR is treated as the project decision. Even if the recommendation is adopt, this ticket does **not** wire embedding ranking into play—that remains a follow-up implementation.

**Blocked by:** 02 — Embedding eval ranker + lexical-vs-embedding comparison

**Status:** ready-for-agent

- [ ] New ADR includes §13.6 fields and cites harness metrics (uncapped primary; ablations and latency noted)
- [ ] Decision is explicitly adopt or reject for embedding-ranked **Memory Brief** in production
- [ ] ADR 0017 points at the successor without rewriting the original lexical-first rationale away
- [ ] No GM turn/opening embedding wiring lands under this ticket
- [ ] Human confirmation of the decision is recorded (comment on the ticket or ADR status) before treat-as-final
