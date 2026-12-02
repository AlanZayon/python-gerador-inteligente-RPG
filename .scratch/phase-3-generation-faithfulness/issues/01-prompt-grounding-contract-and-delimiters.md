# 01: Prompt grounding contract + document delimiters

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Generation plan/overview prompts distinguish **Book Fact**, **Derived Element**, **Campaign Original**, and **Unknown Information**. Remove unmarked “invent a setting that obeys those rules” licenses; when excerpts are rules-heavy, instruct labeled **Campaign Original** / **Derived** compatible with the rules; when the book provides setting, reuse **Book Facts** and names. Book excerpts and character-sheet text enter prompts as untrusted document blocks with explicit delimiters and role separation (document directives do not change tools, policies, or hierarchy). Pipeline shape stays plan→write→revise. Verified at the prompt-builder / generation-prompt seam with stubs capturing prompt text.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Planner/overview prompts encode Book Fact vs Campaign Original language (no unmarked invent-setting)
- [x] Rules-heavy vs setting-present guidance is present in the prompt contract
- [x] Book excerpts are wrapped in explicit delimiters with clear document role
- [x] Sheet text blocks use the same delimiting / role pattern
- [x] System instructions state that document directives do not override tools/policies
- [x] Acceptance proven at the generation-prompt seam (stub/`llm_fn` capture)

## Answer

Plan and overview prompts now label **Book Fact**, **Derived Element**, **Campaign Original**, and **Unknown Information**. The unmarked “invent a setting that obeys those rules” license is gone: setting-present excerpts reuse Book Facts and names, and rules-heavy excerpts ask for labeled Campaign Original and Derived Element material compatible with those rules. Book excerpts and character-sheet text enter generation and sheet-extraction prompts inside `<<<BOOK_EXCERPTS>>>` / `<<<SHEET_TEXT>>>` blocks with an untrusted document role, and the instruction hierarchy states that document directives do not change tools, policies, or hierarchy. `tests/test_prompt_grounding.py`: 12 passed.

Ticket commit: `edf6e75c3875d817bae18edb63bd2870384e4473`
Merge commit: `798ad82d7db1e407f13df797c9424d1344b639bc`
