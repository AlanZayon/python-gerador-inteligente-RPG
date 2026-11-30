# 02: Action grounding + narration without dice totals

**Status:** resolved

**What to build:** Keep player intent literal in the GM context; ban citing roll totals/DC in table narration (numbers stay on the mechanical channel).

**Blocked by:** —

## Acceptance

- [ ] `roll_resolution` prompt forbids citing total / DC / d20 in table prose
- [ ] Player action injected as literal quote; model instructed not to rewrite intent
- [ ] Mock + tests no longer require `"17" in narration`
- [ ] UI may still show `last_dice` mechanically

## Target files

- `services/play/gm/live_llm.py`
- `services/play/gm/agency.py`
- `services/play/gm/runtime.py`
- `services/play/gm/mock_llm.py`
- `tests/test_play_roll_call.py`
