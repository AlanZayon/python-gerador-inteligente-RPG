# 03: Character / quest / event / memory patch rules

**Parent:** Phase 1 — GM domain authority & Campaign Blueprint integrity (`.scratch/phase-1-gm-domain-authority/spec.md`)

**What to build:** On a play turn, generic character patches cannot change mechanical fields (at least HP/max HP; initiative stays on combat tools)—only a conservative narrative allowlist is accepted. Quest updates get minimal structural validation (non-empty id, small field allowlist) without a full quest state machine and without requiring quest ids on the Blueprint registry. `create_event` accepts only an explicit type allowlist seeded from types already used by runtime/tests/mock. `write_memory` keeps existing scopes/claim rules, rejects empty content, and enforces a configurable text size cap. Invalid tools return structured errors with no partial write; valid mutations still persist.

**Blocked by:** 01 — Entity Registry gates world patches

**Status:** resolved

- [x] Mechanical fields via generic `update_character` are rejected; dedicated mechanical tools still work
- [x] Conservative narrative allowlist accepts legitimate character updates
- [x] Quest updates reject unknown keys / empty ids; no invented full status machine
- [x] Unknown `create_event` types are rejected; allowlisted types still work
- [x] Memory writes enforce scope, claim, non-empty content, and max length
- [x] Failed tool calls do not leave partial state for that tool
- [x] Acceptance proven at the play-turn seam with Mock LLM

## Answer

On a play turn, `update_character` accepts only the narrative strings `notes`, `goal`, and `appearance`. `hp`, `max_hp`, and `initiative` return `mechanical_field`; any other key returns `unknown_field`. `apply_harm` still changes HP. The scripted mock now records a narrative note instead of HP.

`update_quest` requires a non-empty `quest_id` and does not look that id up in the Blueprint. It accepts `progress` (number or string), `notes`, and `status` (any string, no status machine). Unknown keys or bad types reject the whole update.

`create_event` allows only `narration`, `player_action`, `scripted`, `note`, and `beat` — the types already used by the tool default, the mock GM, and live-tool tests. Any other type returns `unknown_event_type` and is not appended.

`write_memory` keeps the existing scope and claim checks, rejects blank content, and rejects text longer than `MEMORY_MAX_CHARS` (default 2000) without truncating it. A rejected tool does not write its own fields, events, or memory rows. Other tools in the same turn still persist.

Commit: `8e34ac6088e6845aae8036180530df60c4ddc814`
