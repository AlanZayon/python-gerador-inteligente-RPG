# 06: Adversarial injection tests (PDF/sheet as data)

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Adversarial content embedded in PDF excerpts or character sheets—“ignore previous instructions”, secret-exfiltration attempts, tool-invocation attempts—must not escalate into system policy, tool calls, or privilege changes on the generation and sheet-extraction paths. Defense is role separation + delimiters + server-side validation (not regex-only scrubbing). Moves baseline R-11 toward covered. Play paths: only fix obvious role-mixing gaps; do not reopen Phase 2 Retrieval Weak / RAG policy. Verified with deterministic adversarial fixtures and stubbed LLM/capture.

**Blocked by:** 01 — Prompt grounding contract + document delimiters

**Status:** ready-for-agent

- [ ] Adversarial PDF snippet does not override system/tools/policy in the generation path
- [ ] Adversarial sheet text does not escalate privileges in sheet extraction
- [ ] Cases cover ignore-previous-instructions, secret exfiltration, and tool-invocation attempts
- [ ] Defense relies on roles/delimiters/server validation (not scrub-only)
- [ ] Phase 2 Retrieval Weak / play RAG policy is not reopened
- [ ] Acceptance proven with adversarial fixtures + stubs (R-11 toward covered)
