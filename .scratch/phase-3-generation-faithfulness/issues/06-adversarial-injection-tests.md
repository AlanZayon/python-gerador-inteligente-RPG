# 06: Adversarial injection tests (PDF/sheet as data)

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Adversarial content embedded in PDF excerpts or character sheets—“ignore previous instructions”, secret-exfiltration attempts, tool-invocation attempts—must not escalate into system policy, tool calls, or privilege changes on the generation and sheet-extraction paths. Defense is role separation + delimiters + server-side validation (not regex-only scrubbing). Moves baseline R-11 toward covered. Play paths: only fix obvious role-mixing gaps; do not reopen Phase 2 Retrieval Weak / RAG policy. Verified with deterministic adversarial fixtures and stubbed LLM/capture.

**Blocked by:** 01 — Prompt grounding contract + document delimiters

**Status:** resolved

- [x] Adversarial PDF snippet does not override system/tools/policy in the generation path
- [x] Adversarial sheet text does not escalate privileges in sheet extraction
- [x] Cases cover ignore-previous-instructions, secret exfiltration, and tool-invocation attempts
- [x] Defense relies on roles/delimiters/server validation (not scrub-only)
- [x] Phase 2 Retrieval Weak / play RAG policy is not reopened
- [x] Acceptance proven with adversarial fixtures + stubs (R-11 toward covered)

## Answer

Hostile PDF and sheet sentences stay inside `<<<BOOK_EXCERPTS>>>` and `<<<SHEET_TEXT>>>` as untrusted data. They are not regex-scrubbed out of the document. `document_authority` refuses structured tool, policy, secret, and system/developer/tool-role channels: plan JSON loses those fields before local domain validation and normalize, and a model reply that is only a tool or policy envelope is dropped so it never becomes manuscript prose. Sheet extraction keeps character fields and hostile backstory prose, drops privilege fields, and does not promote a tool envelope into the character name. Book Fact grounding, document delimiters, local plan domain checks, normalize-without-padding, and post-revise Blueprint revalidation stay in place. Phase 2 Retrieval Weak / play RAG policy is untouched. `tests/test_adversarial_injection.py` and `tests/test_prompt_grounding.py`: 18 passed.

Ticket commit: `c980889608e7988bfa8fc10ef45a7e186c785d75`
Ticket tip: `dd9be14c015e93a9d3f5d78e85b825c5635355bf`
Merge commit: `4987962274dd6460dbd15de98498d0f3f0b33437`
