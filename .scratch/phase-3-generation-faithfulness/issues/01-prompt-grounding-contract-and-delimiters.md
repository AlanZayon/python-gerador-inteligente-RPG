# 01: Prompt grounding contract + document delimiters

**Parent:** Phase 3 — Generation faithfulness, Blueprint alignment, and prompt safety (`.scratch/phase-3-generation-faithfulness/spec.md`)

**What to build:** Generation plan/overview prompts distinguish **Book Fact**, **Derived Element**, **Campaign Original**, and **Unknown Information**. Remove unmarked “invent a setting that obeys those rules” licenses; when excerpts are rules-heavy, instruct labeled **Campaign Original** / **Derived** compatible with the rules; when the book provides setting, reuse **Book Facts** and names. Book excerpts and character-sheet text enter prompts as untrusted document blocks with explicit delimiters and role separation (document directives do not change tools, policies, or hierarchy). Pipeline shape stays plan→write→revise. Verified at the prompt-builder / generation-prompt seam with stubs capturing prompt text.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Planner/overview prompts encode Book Fact vs Campaign Original language (no unmarked invent-setting)
- [ ] Rules-heavy vs setting-present guidance is present in the prompt contract
- [ ] Book excerpts are wrapped in explicit delimiters with clear document role
- [ ] Sheet text blocks use the same delimiting / role pattern
- [ ] System instructions state that document directives do not override tools/policies
- [ ] Acceptance proven at the generation-prompt seam (stub/`llm_fn` capture)
