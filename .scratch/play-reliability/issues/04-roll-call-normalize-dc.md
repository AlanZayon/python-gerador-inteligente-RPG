# 04: Roll Call normalize + DC scale (dnd5e)

**Status:** resolved

**What to build:** Server-side mechanics profile for `dnd5e`: skill→ability map, derive notation from sheet, DC scale 10/15/20 when omitted; soft validation for other presets.

**Blocked by:** 03

## Acceptance

- [ ] `services/play/gm/mechanics_profile.py` with dnd5e map + DC scale
- [ ] `request_roll` normalizes skill / notation / dc before persisting Roll Call
- [ ] Log `(skill, dc, source, rag_hit)` for telemetry
- [ ] Prompt nudges `lookup_rules` before checks; tool is final authority after normalize
- [ ] Tests: Perception→Wisdom, derived mod, DC fill

## Target files

- `services/play/gm/mechanics_profile.py` (new)
- `services/play/gm/tools.py`
- `services/play/gm/live_llm.py`
- `services/system_presets.py` (optional hook)
- tests under `tests/`
