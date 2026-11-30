"""Preset mechanical profiles — normalize Roll Calls without a full rules engine."""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

logger = logging.getLogger(__name__)

# D&D 5e / common PT+EN skill → ability
DND5E_SKILL_ABILITY: dict[str, str] = {
    "acrobatics": "Dexterity",
    "acrobacia": "Dexterity",
    "animal handling": "Wisdom",
    "adestrar animais": "Wisdom",
    "arcana": "Intelligence",
    "arcanismo": "Intelligence",
    "athletics": "Strength",
    "atletismo": "Strength",
    "deception": "Charisma",
    "enganacao": "Charisma",
    "enganação": "Charisma",
    "history": "Intelligence",
    "historia": "Intelligence",
    "história": "Intelligence",
    "insight": "Wisdom",
    "intuicao": "Wisdom",
    "intuição": "Wisdom",
    "intimidation": "Charisma",
    "intimidacao": "Charisma",
    "intimidação": "Charisma",
    "investigation": "Intelligence",
    "investigacao": "Intelligence",
    "investigação": "Intelligence",
    "medicine": "Wisdom",
    "medicina": "Wisdom",
    "nature": "Intelligence",
    "natureza": "Intelligence",
    "perception": "Wisdom",
    "percepcao": "Wisdom",
    "percepção": "Wisdom",
    "performance": "Charisma",
    "atuacao": "Charisma",
    "atuação": "Charisma",
    "persuasion": "Charisma",
    "persuasao": "Charisma",
    "persuasão": "Charisma",
    "religion": "Intelligence",
    "religiao": "Intelligence",
    "religião": "Intelligence",
    "sleight of hand": "Dexterity",
    "prestidigitacao": "Dexterity",
    "prestidigitação": "Dexterity",
    "stealth": "Dexterity",
    "furtividade": "Dexterity",
    "survival": "Wisdom",
    "sobrevivencia": "Wisdom",
    "sobrevivência": "Wisdom",
}

ABILITY_ALIASES: dict[str, str] = {
    "str": "Strength",
    "strength": "Strength",
    "forca": "Strength",
    "força": "Strength",
    "dex": "Dexterity",
    "dexterity": "Dexterity",
    "destreza": "Dexterity",
    "con": "Constitution",
    "constitution": "Constitution",
    "constituicao": "Constitution",
    "constituição": "Constitution",
    "int": "Intelligence",
    "intelligence": "Intelligence",
    "inteligencia": "Intelligence",
    "inteligência": "Intelligence",
    "wis": "Wisdom",
    "wisdom": "Wisdom",
    "sabedoria": "Wisdom",
    "sab": "Wisdom",
    "cha": "Charisma",
    "charisma": "Charisma",
    "carisma": "Charisma",
    "car": "Charisma",
}

DC_SCALE_DND5E = {"easy": 10, "medium": 15, "hard": 20, "default": 15}


def _fold(text: str | None) -> str:
    raw = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in raw if not unicodedata.combining(ch)).lower().strip()


def _ability_mod_from_score(score: int) -> int:
    return (int(score) - 10) // 2


def parse_skill_label(skill: str | None) -> tuple[str, str | None]:
    """Return (skill_name, ability_hint) from labels like 'Sabedoria (Percepção)'."""
    raw = (skill or "").strip() or "check"
    m = re.match(r"^(.+?)\s*\((.+?)\)\s*$", raw)
    if m:
        left, right = m.group(1).strip(), m.group(2).strip()
        left_f, right_f = _fold(left), _fold(right)
        if left_f in ABILITY_ALIASES or left_f in {_fold(a) for a in ABILITY_ALIASES.values()}:
            return right, left
        if right_f in ABILITY_ALIASES or right_f in {_fold(a) for a in ABILITY_ALIASES.values()}:
            return left, right
        return right, left
    return raw, None


def resolve_ability_for_skill(skill: str, preset: str | None, ability_hint: str | None = None) -> str | None:
    preset_key = (preset or "").strip().lower()
    # Preset skill map wins over a model-supplied ability hint (fixes INT/WIS swaps).
    if preset_key == "dnd5e":
        folded = _fold(skill)
        if folded in DND5E_SKILL_ABILITY:
            return DND5E_SKILL_ABILITY[folded]
        for key, ability in DND5E_SKILL_ABILITY.items():
            if key in folded or folded in key:
                return ability
    if ability_hint:
        folded = _fold(ability_hint)
        if folded in ABILITY_ALIASES:
            return ABILITY_ALIASES[folded]
        for canon in set(ABILITY_ALIASES.values()):
            if _fold(canon) == folded:
                return canon
    return None


_SKILL_SYNONYMS: list[set[str]] = [
    {"perception", "percepcao"},
    {"stealth", "furtividade"},
    {"athletics", "atletismo"},
    {"acrobatics", "acrobacia"},
    {"arcana", "arcanismo"},
    {"history", "historia"},
    {"insight", "intuicao"},
    {"intimidation", "intimidacao"},
    {"investigation", "investigacao"},
    {"medicine", "medicina"},
    {"nature", "natureza"},
    {"performance", "atuacao"},
    {"persuasion", "persuasao"},
    {"religion", "religiao"},
    {"sleight of hand", "prestidigitacao"},
    {"survival", "sobrevivencia"},
    {"deception", "enganacao"},
    {"animal handling", "adestrar animais"},
]


def _skill_aliases(skill: str) -> set[str]:
    folded = _fold(skill)
    aliases = {folded}
    for cluster in _SKILL_SYNONYMS:
        if folded in cluster:
            aliases |= cluster
    return aliases


def _lookup_skill_modifier(sheet: dict | None, skill: str) -> int | None:
    if not isinstance(sheet, dict):
        return None
    skills = sheet.get("skills") or {}
    aliases = _skill_aliases(skill)
    for name, entry in skills.items():
        nf = _fold(name)
        if nf in aliases or aliases & _skill_aliases(name):
            if isinstance(entry, dict) and entry.get("modifier") is not None:
                try:
                    return int(entry["modifier"])
                except (TypeError, ValueError):
                    pass
            try:
                return int(entry)
            except (TypeError, ValueError):
                pass
    return None


def _lookup_ability_modifier(sheet: dict | None, ability: str | None) -> int | None:
    if not ability or not isinstance(sheet, dict):
        return None
    mods = sheet.get("modifiers") or {}
    scores = sheet.get("ability_scores") or {}
    folded = _fold(ability)
    aliases = {folded, _fold(ABILITY_ALIASES.get(folded, "")), folded[:3]}
    for key, val in mods.items():
        if _fold(key) in aliases or _fold(key)[:3] == folded[:3]:
            try:
                return int(val)
            except (TypeError, ValueError):
                continue
    for key, score in scores.items():
        if _fold(key) in aliases or _fold(key)[:3] == folded[:3]:
            try:
                return _ability_mod_from_score(int(score))
            except (TypeError, ValueError):
                continue
    return None


def format_check_skill(skill: str, ability: str | None) -> str:
    if not ability:
        return skill
    # Prefer "Ability (Skill)" when skill is not already the ability
    if _fold(skill) == _fold(ability):
        return ability
    return f"{ability} ({skill})"


def choose_dc(dc: int | None, *, preset: str | None, rag_hit: bool = False) -> tuple[int | None, str]:
    """Return (dc, source). Soft-fill for dnd5e when the model omits a DC.

    A rules lookup may change which scale step is used. It never relabels the
    origin as book or RAG evidence. Sources here are only model, preset_scale,
    or omitted. Initiative is applied by the Roll Call tool after this.
    """
    if dc is not None:
        return dc, "model"
    if (preset or "").strip().lower() == "dnd5e":
        step = "medium" if rag_hit else "default"
        return DC_SCALE_DND5E[step], "preset_scale"
    return None, "omitted"


def normalize_roll_call(
    *,
    skill: str,
    notation: str | None,
    modifier: int | None,
    dc: int | None,
    reason: str | None,
    system_preset: str | None,
    actor_sheet: dict | None,
    rag_hit: bool = False,
) -> dict[str, Any]:
    """
    Normalize a request_roll payload.

    Returns dict with skill, notation, modifier, dc, ability, dc_source, skill_source.
    """
    skill_name, ability_hint = parse_skill_label(skill)
    ability = resolve_ability_for_skill(skill_name, system_preset, ability_hint)
    # Correct wrong ability in labels like "Inteligência (Percepção)" for dnd5e
    if ability and ability_hint:
        hint_canon = ABILITY_ALIASES.get(_fold(ability_hint))
        if not hint_canon:
            for canon in set(ABILITY_ALIASES.values()):
                if _fold(canon) == _fold(ability_hint):
                    hint_canon = canon
                    break
        if hint_canon and _fold(hint_canon) != _fold(ability):
            skill_out = format_check_skill(skill_name, ability)
            skill_source = "preset_correct"
        else:
            # Keep original language/label when the ability hint already matches
            skill_out = skill if "(" in skill else format_check_skill(skill_name, ability)
            skill_source = "model"
    elif ability:
        # Prefer leaving a bare skill name alone for generic UX; only expand when correcting
        if (system_preset or "").strip().lower() == "dnd5e" and "(" not in skill:
            skill_out = skill_name
            skill_source = "preset_map"
        else:
            skill_out = format_check_skill(skill_name, ability)
            skill_source = "preset_map"
    else:
        skill_out = skill_name
        skill_source = "model"

    sheet_mod = _lookup_skill_modifier(actor_sheet, skill_name)
    if sheet_mod is None:
        sheet_mod = _lookup_ability_modifier(actor_sheet, ability)

    mod = modifier if modifier is not None else 0
    notation_out = (notation or "1d20").strip() or "1d20"
    if sheet_mod is not None:
        mod = sheet_mod
        # Rebuild 1d20±N when sheet owns the mod
        if re.match(r"^1?d20([+-]\d+)?$", notation_out.replace(" ", ""), re.I) or notation_out in {
            "1d20",
            "d20",
        }:
            sign = f"+{mod}" if mod >= 0 else str(mod)
            notation_out = f"1d20{sign}" if mod != 0 else "1d20"

    dc_out, dc_source = choose_dc(dc, preset=system_preset, rag_hit=rag_hit)

    logger.info(
        "roll_normalize skill=%s dc=%s dc_source=%s skill_source=%s rag_hit=%s preset=%s",
        skill_out,
        dc_out,
        dc_source,
        skill_source,
        rag_hit,
        system_preset,
    )
    return {
        "skill": skill_out,
        "notation": notation_out,
        "modifier": mod,
        "dc": dc_out,
        "ability": ability,
        "dc_source": dc_source,
        "skill_source": skill_source,
        "reason": reason or "",
    }
