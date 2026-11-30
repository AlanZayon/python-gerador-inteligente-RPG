# 03: Structured sheet brief + memories in live prompt

**Status:** resolved

**What to build:** Extract typed ability/skill/modifier fields; inject structured sheet + relevant memories into the live GM flight.

**Blocked by:** —

## Acceptance

- [ ] Sheet schema includes `ability_scores` / `skills` / `modifiers` (keep text blobs)
- [ ] `_sheet_brief` returns structured mods, not only truncated text
- [ ] Session / campaign / acting character_private memories included in live prompt
- [ ] Tests for brief shape and memory injection

## Target files

- `services/sheet_extraction.py`
- `services/play/gm/runtime.py`
- `services/play/memory.py`
- `services/play/gm/live_llm.py`
- `tests/test_play_memory.py` / sheet tests
