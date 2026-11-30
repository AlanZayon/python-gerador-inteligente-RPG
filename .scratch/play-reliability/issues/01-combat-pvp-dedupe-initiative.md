# 01: Combat PvP, dedupe, initiative without DC

**Status:** resolved

**What to build:** Fix light combat so PCs can be on opposing sides, combatants are not duplicated, and initiative Roll Calls never carry a DC.

**Blocked by:** —

## Acceptance

- [ ] `begin_combat` accepts per-PC `sides` / `character_ids` with `party` | `opposition` | `neutral`
- [ ] Default remains: seated claimed PCs → `party` when sides omitted
- [ ] Deduplicate by `character_id` and normalized name
- [ ] `request_roll` for initiative forces `dc=null`
- [ ] Tests cover PvP sides, dedupe, and initiative without DC

## Target files

- `services/play/gm/tools.py` (`_tool_begin_combat`, `request_roll`)
- `services/play/gm/combat.py`
- `tests/test_play_combat.py`
