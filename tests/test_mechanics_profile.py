"""Preset Roll Call normalization."""

from services.play.gm.mechanics_profile import (
    normalize_roll_call,
    parse_skill_label,
    resolve_ability_for_skill,
)


def test_perception_maps_to_wisdom():
    assert resolve_ability_for_skill("Percepção", "dnd5e") == "Wisdom"
    assert resolve_ability_for_skill("Perception", "dnd5e") == "Wisdom"


def test_wrong_ability_label_corrected():
    out = normalize_roll_call(
        skill="Inteligência (Percepção)",
        notation="1d20+2",
        modifier=2,
        dc=15,
        reason="listen",
        system_preset="dnd5e",
        actor_sheet={
            "ability_scores": {"Wisdom": 14, "Intelligence": 8},
            "skills": {"Perception": {"ability": "Wisdom", "modifier": 5}},
            "modifiers": {},
        },
    )
    assert "Wisdom" in out["skill"] or "Sabedoria" in out["skill"] or "Percepção" in out["skill"]
    assert out["ability"] == "Wisdom"
    assert out["modifier"] == 5
    assert out["notation"] == "1d20+5"
    assert out["skill_source"] == "preset_correct"


def test_dc_filled_from_dnd5e_scale_when_omitted():
    out = normalize_roll_call(
        skill="Athletics",
        notation="1d20",
        modifier=None,
        dc=None,
        reason="climb",
        system_preset="dnd5e",
        actor_sheet={"ability_scores": {"Strength": 16}, "skills": {}, "modifiers": {}},
    )
    assert out["dc"] == 15
    assert out["dc_source"] == "preset_scale"
    assert out["modifier"] == 3
    assert out["notation"] == "1d20+3"


def test_generic_preset_does_not_invent_dc():
    out = normalize_roll_call(
        skill="Climb",
        notation="1d20",
        modifier=0,
        dc=None,
        reason="climb",
        system_preset="generic",
        actor_sheet={},
    )
    assert out["dc"] is None
    assert out["dc_source"] == "omitted"


def test_parse_skill_label():
    skill, ability = parse_skill_label("Sabedoria (Percepção)")
    assert skill == "Percepção"
    assert ability == "Sabedoria"
