# 03: Character / quest / event / memory patch rules

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** On a play turn, generic character patches cannot change mechanical fields (at least HP/max HP; initiative stays on combat tools)—only a conservative narrative allowlist is accepted. Quest updates get minimal structural validation (non-empty id, small field allowlist) without a full quest state machine and without requiring quest ids on the Blueprint registry. `create_event` accepts only an explicit type allowlist seeded from types already used by runtime/tests/mock. `write_memory` keeps existing scopes/claim rules, rejects empty content, and enforces a configurable text size cap. Invalid tools return structured errors with no partial write; valid mutations still persist.

**Blocked by:** 01 — Entity Registry gates world patches

**Status:** ready-for-agent

- [ ] Mechanical fields via generic `update_character` are rejected; dedicated mechanical tools still work
- [ ] Conservative narrative allowlist accepts legitimate character updates
- [ ] Quest updates reject unknown keys / empty ids; no invented full status machine
- [ ] Unknown `create_event` types are rejected; allowlisted types still work
- [ ] Memory writes enforce scope, claim, non-empty content, and max length
- [ ] Failed tool calls do not leave partial state for that tool
- [ ] Acceptance proven at the play-turn seam with Mock LLM
