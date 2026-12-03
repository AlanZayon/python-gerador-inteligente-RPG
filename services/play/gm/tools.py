"""MVP GM tools — server-authoritative dice and state mutations."""

from __future__ import annotations

import json
import random
import re
import uuid
from typing import Any, Callable

from models.entities import CampaignCharacter, GameEvent, GameSession, SessionPlayer
from services.play.gm.state import dump_state, load_state

DiceRng = Callable[[int], int]


def default_dice_rng(sides: int) -> int:
    return random.randint(1, sides)


TOOL_SPECS = [
    {
        "name": "lookup_rules",
        "description": (
            "Search the uploaded rulebook for mechanics relevant to this beat. "
            "Use before calling for a Player Character check. "
            "If retrieval_weak is true, the excerpts are not enough to state a "
            "specific book rule as fact."
        ),
        "parameters": {"query": "string search for checks, DCs, skills, or procedures"},
    },
    {
        "name": "request_roll",
        "description": (
            "Issue a Roll Call for a Player Character. Does not roll. "
            "The targeted Player must confirm before the server RNG resolves. "
            "Never use roll_dice or perform_check for a PC check. "
            "If the Player may choose between two checks, pass alternatives "
            "[{skill, notation, dc}] — do not mash 'or'/'ou' into skill. "
            "Attack/damage Roll Calls are rejected (combat_required) unless a "
            "Combat Encounter is active, and (initiative_required) until the "
            "acting Combatant has initiative. Initiative rolls are always allowed."
        ),
        "parameters": {
            "skill": "string skill or check name",
            "notation": "string like 1d20+3 or 3d6",
            "reason": "string why this check is called",
            "character_id": "string optional, defaults to acting Character",
            "dc": "int optional target number",
            "modifier": "int optional if notation has no modifier",
            "success_rule": "meet_or_beat or roll_under, optional",
            "alternatives": "optional list of {skill, notation, dc} when the Player chooses",
        },
    },
    {
        "name": "roll_dice",
        "description": (
            "Roll dice immediately for hidden GM/NPC rolls only. "
            "Never use this for a Player Character check — use request_roll."
        ),
        "parameters": {"notation": "string like 1d20+3", "reason": "string"},
    },
    {
        "name": "perform_check",
        "description": (
            "Roll a d20 check immediately for hidden GM/NPC rolls only. "
            "For a Player Character check use request_roll."
        ),
        "parameters": {"skill": "string", "dc": "int optional", "modifier": "int"},
    },
    {
        "name": "read_world_state",
        "description": "Read current Campaign State.",
        "parameters": {},
    },
    {
        "name": "update_world_state",
        "description": (
            "Patch scene/location/npc_flags/clocks/notes. "
            "location and npc_flags keys must each match one Planned Entity "
            "in the Entity Registry. Unknown or ambiguous names reject the whole patch."
        ),
        "parameters": {"patch": "object"},
    },
    {
        "name": "create_event",
        "description": (
            "Append a game event. type must be one of "
            "narration, player_action, scripted, note, beat."
        ),
        "parameters": {"type": "string", "payload": "object"},
    },
    {
        "name": "update_character",
        "description": (
            "Update narrative character fields only: notes, goal, appearance. "
            "hp, max_hp, and initiative are rejected; use combat tools for those."
        ),
        "parameters": {"character_id": "string", "fields": "object"},
    },
    {
        "name": "update_quest",
        "description": (
            "Update quest progress, notes, or status. quest_id must be a "
            "non-empty string and is not checked against the Blueprint."
        ),
        "parameters": {"quest_id": "string", "fields": "object"},
    },
    {
        "name": "write_memory",
        "description": (
            "Persist session, campaign, or character-private knowledge. "
            "Content must be non-empty and within the configured size cap. "
            "Optional kind is observed (default), hypothesis, or secret. "
            "Kind labels trust; it does not change who can see the memory."
        ),
        "parameters": {
            "scope": "session|campaign|character_private",
            "content": "string",
            "character_id": "string optional for character_private",
            "kind": "observed|hypothesis|secret optional, default observed",
        },
    },
    {
        "name": "begin_combat",
        "description": (
            "Start a light Combat Encounter tracker. Required as soon as violence "
            "against a creature is declared (PC attacks, NPC attacks the party, or "
            "the table joins a fight) — before any attack or damage roll. "
            "Not for threats without a blow, attacking objects, practice, or surrender. "
            "Pass NPCs as a list of {name, side, hp, max_hp}. Claimed PCs are added "
            "automatically; default side is party. For PvP, pass pc_sides as "
            "{character_id: side} or a list of {character_id|name, side} with "
            "party|opposition|neutral — do not list PCs again under npcs. "
            "Call lookup_rules for initiative/attack procedures first; after this, "
            "roll initiative (no DC), then attacks on turn. Does not roll dice."
        ),
        "parameters": {
            "npcs": "optional list of {name, side, hp, max_hp, notes}",
            "pc_sides": "optional map character_id→side or list of {character_id|name, side}",
            "sides": "optional alias for pc_sides",
            "reason": "string optional why combat starts",
        },
    },
    {
        "name": "set_combatant_initiative",
        "description": (
            "Set initiative for one combatant after a roll. Use the server "
            "dice total — do not invent the number."
        ),
        "parameters": {
            "combatant_id": "string combatant id, character_id, or name",
            "initiative": "number initiative value",
        },
    },
    {
        "name": "next_turn",
        "description": "Advance to the next combatant in initiative order; bump round when wrapping.",
        "parameters": {"summary": "string optional beat summary for the combat log"},
    },
    {
        "name": "apply_harm",
        "description": (
            "Apply harm after authoritative dice. Subtract from hp or add to a "
            "named resource. Do not invent amounts — use the rolled total."
        ),
        "parameters": {
            "combatant_id": "string combatant id, character_id, or name",
            "amount": "int harm amount",
            "resource": "optional resource key instead of hp",
            "summary": "string optional",
        },
    },
    {
        "name": "apply_heal",
        "description": "Heal hp or reduce a named resource after authoritative dice.",
        "parameters": {
            "combatant_id": "string combatant id, character_id, or name",
            "amount": "int heal amount",
            "resource": "optional resource key instead of hp",
            "summary": "string optional",
        },
    },
    {
        "name": "update_combatant",
        "description": "Patch combatant status tags, notes, or resources (not a substitute for apply_harm).",
        "parameters": {
            "combatant_id": "string combatant id, character_id, or name",
            "fields": "object with status, notes, resources, side",
        },
    },
    {
        "name": "end_combat",
        "description": "End the Combat Encounter and clear the tracker from Campaign State.",
        "parameters": {"summary": "string optional outcome summary"},
    },
]

TOOL_NAMES = {spec["name"] for spec in TOOL_SPECS}


def openai_tool_definitions() -> list[dict]:
    """OpenAI-compatible tools array for chat completions."""
    tools = []
    for spec in TOOL_SPECS:
        props = {}
        required = []
        for key, desc in (spec.get("parameters") or {}).items():
            props[key] = {"type": "string", "description": str(desc)}
            if "optional" not in str(desc).lower():
                required.append(key)
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "additionalProperties": True,
                    },
                },
            }
        )
    return tools


class ToolContext:
    def __init__(
        self,
        db,
        gs: GameSession,
        actor_user_id: str,
        actor_character_id: str | None,
        dice_rng: DiceRng | None = None,
        book_id: str | None = None,
        retrieve_fn=None,
        purpose: str = "gm_turn",
    ):
        self.db = db
        self.gs = gs
        self.actor_user_id = actor_user_id
        self.actor_character_id = actor_character_id
        self.dice_rng = dice_rng or default_dice_rng
        self.book_id = book_id
        self.retrieve_fn = retrieve_fn
        self.purpose = purpose or "gm_turn"
        self.state = load_state(gs.state_json)
        self.tool_results: list[dict[str, Any]] = []
        self.events_out: list[dict[str, Any]] = []
        self._pending_publish: list[GameEvent] = []

    def _next_seq(self) -> int:
        last = (
            self.db.query(GameEvent)
            .filter(GameEvent.game_session_id == self.gs.id)
            .order_by(GameEvent.seq.desc())
            .first()
        )
        return (last.seq if last else 0) + 1

    def append_event(
        self,
        event_type: str,
        payload: dict,
        target_id: str | None = None,
    ) -> GameEvent:
        ev = GameEvent(
            game_session_id=self.gs.id,
            seq=self._next_seq(),
            type=event_type,
            actor_id=self.actor_user_id,
            target_id=target_id,
            payload_json=json.dumps(payload, ensure_ascii=False),
        )
        self.db.add(ev)
        self.db.flush()
        out = {
            "id": ev.id,
            "seq": ev.seq,
            "type": ev.type,
            "payload": payload,
        }
        self.events_out.append(out)
        self._pending_publish.append(ev)
        return ev

    def persist_state(self, bump_version: bool = False) -> None:
        self.gs.state_json = dump_state(self.state)
        if bump_version:
            self.gs.state_version = int(self.gs.state_version or 0) + 1
        if self.state.get("scene"):
            self.gs.current_scene = self.state["scene"]


def _parse_notation(notation: str) -> tuple[int, int, int]:
    text = (notation or "1d20").lower().replace(" ", "")
    mod = 0
    if "+" in text:
        text, mod_s = text.split("+", 1)
        mod = int(mod_s or 0)
    elif "-" in text[1:]:
        idx = text.find("-", 1)
        mod = -int(text[idx + 1 :] or 0)
        text = text[:idx]
    if "d" not in text:
        return 1, 20, mod
    n_s, sides_s = text.split("d", 1)
    n = int(n_s or 1)
    sides = int(sides_s or 20)
    return max(1, n), max(2, sides), mod


def _character_claimed_in_session(ctx: ToolContext, character_id: str) -> bool:
    return (
        ctx.db.query(SessionPlayer)
        .filter(
            SessionPlayer.game_session_id == ctx.gs.id,
            SessionPlayer.character_id == character_id,
        )
        .first()
        is not None
    )


def _optional_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _system_preset_for_session(ctx: ToolContext) -> str:
    from models.entities import Campaign, Job

    campaign = (
        ctx.db.query(Campaign).filter(Campaign.id == ctx.gs.campaign_id).first()
    )
    if not campaign:
        return "generic"
    job = ctx.db.query(Job).filter(Job.id == campaign.job_id).first()
    return (job.system_preset if job and job.system_preset else None) or "generic"


def _actor_sheet_dict(ctx: ToolContext, character_id: str) -> dict:
    from services.sheet_extraction import normalize_sheet_structure

    char = (
        ctx.db.query(CampaignCharacter)
        .filter(CampaignCharacter.id == character_id)
        .first()
    )
    if not char:
        return normalize_sheet_structure({})
    try:
        raw = json.loads(char.sheet_json or "{}")
    except json.JSONDecodeError:
        raw = {}
    return normalize_sheet_structure(raw if isinstance(raw, dict) else {})


def _notation_has_explicit_modifier(notation: str) -> bool:
    text = (notation or "").lower().replace(" ", "")
    if "+" in text:
        return True
    return "-" in text[1:]


def split_skill_alternatives(skill: str) -> list[str]:
    """Split 'Perception or Stealth' / 'A (X) ou B (Y)' / 'Carisma (Intimidação ou Persuasão)'."""
    text = (skill or "").strip()
    if not text:
        return []
    top = _split_top_level_or(text)
    if len(top) > 1:
        return top
    inner = _split_ability_inner_or(text)
    if inner:
        return inner
    return [text]


def _split_top_level_or(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
            continue
        if depth == 0:
            rest = text[i:]
            lower = rest.lower()
            if lower.startswith(" ou "):
                chunk = "".join(buf).strip()
                if chunk:
                    parts.append(chunk)
                buf = []
                i += 4
                continue
            if lower.startswith(" or "):
                chunk = "".join(buf).strip()
                if chunk:
                    parts.append(chunk)
                buf = []
                i += 4
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_ability_inner_or(text: str) -> list[str]:
    if "(" not in text or not text.endswith(")"):
        return []
    ability, _, inner = text[:-1].partition("(")
    ability = ability.strip()
    inner_parts = _split_top_level_or(inner.strip())
    if not ability or len(inner_parts) < 2:
        return []
    return [f"{ability} ({part.strip()})" for part in inner_parts]


def _parse_alternatives_arg(raw) -> list[dict]:
    if raw is None or raw == "":
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            names = split_skill_alternatives(raw)
            return [{"skill": name} for name in names] if len(names) > 1 else []
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, str):
            skill = item.strip()
            if skill:
                out.append({"skill": skill})
            continue
        if not isinstance(item, dict):
            continue
        skill = (item.get("skill") or "").strip()
        if not skill:
            continue
        entry = {"skill": skill}
        if item.get("notation"):
            entry["notation"] = str(item.get("notation")).strip()
        if item.get("dc") is not None and item.get("dc") != "":
            entry["dc"] = _optional_int(item.get("dc"))
        if item.get("dc_source"):
            entry["dc_source"] = str(item.get("dc_source"))
        if item.get("modifier") is not None and item.get("modifier") != "":
            entry["modifier"] = _optional_int(item.get("modifier")) or 0
        out.append(entry)
    return out


def attach_roll_alternatives(pending: dict, args: dict | None = None) -> dict:
    args = args or {}
    parsed = _parse_alternatives_arg(args.get("alternatives"))
    if len(parsed) < 2:
        names = split_skill_alternatives(pending.get("skill") or "")
        parsed = [{"skill": name} for name in names]
    if len(parsed) < 2:
        return pending
    notation = pending.get("notation") or "1d20"
    modifier = pending.get("modifier") or 0
    dc = pending.get("dc")
    alts = []
    for item in parsed:
        alt = {
            "skill": item["skill"],
            "notation": item.get("notation") or notation,
            "modifier": item["modifier"] if "modifier" in item else modifier,
            "dc": item["dc"] if "dc" in item else dc,
        }
        if item.get("dc_source"):
            alt["dc_source"] = item["dc_source"]
        alts.append(alt)
    pending["alternatives"] = alts
    return pending


def apply_roll_choice(
    pending: dict,
    *,
    chosen_skill: str | None = None,
    chosen_index: int | None = None,
) -> dict:
    alts = pending.get("alternatives")
    if not isinstance(alts, list) or len(alts) < 2:
        return {"ok": True, "pending": pending}
    chosen = None
    if chosen_index is not None:
        try:
            idx = int(chosen_index)
        except (TypeError, ValueError):
            idx = -1
        if 0 <= idx < len(alts):
            chosen = alts[idx]
    needle = (chosen_skill or "").strip().lower()
    if chosen is None and needle:
        exact = [a for a in alts if (a.get("skill") or "").strip().lower() == needle]
        if len(exact) == 1:
            chosen = exact[0]
        else:
            partial = [a for a in alts if needle in (a.get("skill") or "").lower()]
            if len(partial) == 1:
                chosen = partial[0]
    if chosen is None:
        return {"ok": False, "error": "needs_choice", "alternatives": alts}
    pending["skill"] = chosen.get("skill") or pending.get("skill")
    if chosen.get("notation"):
        pending["notation"] = chosen["notation"]
    if "dc" in chosen:
        pending["dc"] = chosen.get("dc")
    if chosen.get("dc_source"):
        pending["dc_source"] = chosen["dc_source"]
    if "modifier" in chosen:
        pending["modifier"] = chosen.get("modifier") or 0
    pending["chosen_skill"] = pending["skill"]
    return {"ok": True, "pending": pending}


def resolve_roll_call(
    ctx: ToolContext,
    pending_id: str | None = None,
    *,
    chosen_skill: str | None = None,
    chosen_index: int | None = None,
) -> dict:
    """Server-side RNG for a pending Roll Call. Clears pending_check."""
    pending = ctx.state.get("pending_check")
    if not isinstance(pending, dict) or not pending:
        return {"ok": False, "error": "no pending Roll Call"}
    if pending_id and pending.get("id") != pending_id:
        return {"ok": False, "error": "Roll Call mismatch"}
    if pending.get("character_id") != ctx.actor_character_id:
        return {"ok": False, "error": "character does not match Roll Call"}
    applied = apply_roll_choice(
        pending, chosen_skill=chosen_skill, chosen_index=chosen_index
    )
    if not applied.get("ok"):
        return applied
    pending = applied["pending"]

    notation = pending.get("notation") or "1d20"
    n, sides, notation_mod = _parse_notation(notation)
    extra_mod = _optional_int(pending.get("modifier")) or 0
    mod = notation_mod if _notation_has_explicit_modifier(notation) else extra_mod
    rolls = [ctx.dice_rng(sides) for _ in range(n)]
    total = sum(rolls) + mod
    dc = _optional_int(pending.get("dc"))
    rule = (pending.get("success_rule") or "meet_or_beat").strip()
    success = None
    if dc is not None:
        success = total <= dc if rule == "roll_under" else total >= dc
    result = {
        "notation": notation,
        "rolls": rolls,
        "modifier": mod,
        "total": total,
        "dc": dc,
        "dc_source": pending.get("dc_source"),
        "success": success,
        "skill": pending.get("skill") or "check",
        "reason": pending.get("reason") or "",
        "success_rule": rule,
        "character_id": pending.get("character_id"),
    }
    ctx.state["last_dice"] = result
    ctx.state["pending_check"] = None
    event_type = "check_result" if pending.get("skill") else "dice_result"
    ctx.append_event(event_type, result, target_id=pending.get("character_id"))
    ctx.persist_state()
    out = {"ok": True, "result": result}
    ctx.tool_results.append({"name": "confirm_roll", "args": {"pending_id": pending_id}, "result": out})
    return out


def _combat_roll_gate(ctx: ToolContext, character_id: str, args: dict) -> dict | None:
    """Initiative-first: attack/damage Roll Calls need an active encounter + initiative."""
    from services.play.gm.combat import (
        combat_is_active,
        combatant_for_character,
        looks_like_attack_or_damage_roll,
    )

    reason = args.get("reason") or ""
    skills = [args.get("skill") or ""]
    alts = args.get("alternatives")
    if isinstance(alts, list):
        skills.extend((a or {}).get("skill") or "" for a in alts if isinstance(a, dict))
    if not any(looks_like_attack_or_damage_roll(s, reason) for s in skills):
        return None
    if not combat_is_active(ctx.state):
        return {
            "ok": False,
            "error": "combat_required",
            "message": (
                "No active Combat Encounter. Call lookup_rules for initiative, then "
                "begin_combat with the hostile NPCs, then request initiative rolls. "
                "Attack only after initiative is set."
            ),
        }
    combatant = combatant_for_character(ctx.state, character_id)
    if combatant and combatant.get("initiative") in (None, ""):
        return {
            "ok": False,
            "error": "initiative_required",
            "message": (
                f"{combatant.get('name') or 'This Combatant'} has no initiative yet. "
                "Request an initiative roll and set_combatant_initiative first."
            ),
        }
    return None


def _campaign_blueprint(ctx: ToolContext) -> dict:
    from models.entities import Campaign

    campaign = ctx.db.query(Campaign).filter(Campaign.id == ctx.gs.campaign_id).first()
    if not campaign or not campaign.blueprint_json:
        return {}
    try:
        data = json.loads(campaign.blueprint_json)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


# Title-case names and CamelCase tokens. Single ordinary words stay color, not identity.
_ENTITY_LIKE_SPAN = re.compile(
    r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b|\b[A-Z][a-z]*[A-Z][A-Za-z]*\b"
)


def _world_entity_refs(patch: dict) -> list[str]:
    """Entity names a world patch would make canonical via location or npc_flags."""
    from services.play.gm.entity_registry import normalize_entity_name

    refs: list[str] = []
    if "location" in patch and isinstance(patch.get("location"), str):
        if normalize_entity_name(patch["location"]):
            refs.append(patch["location"])
    flags = patch.get("npc_flags")
    if isinstance(flags, dict):
        for key in flags:
            if isinstance(key, str) and normalize_entity_name(key):
                refs.append(key)
    return refs


def _freeform_entity_refs(patch: dict) -> list[str]:
    """Entity-like names smuggled through scene, notes, or clocks."""
    refs: list[str] = []
    texts: list[str] = []
    scene = patch.get("scene")
    if isinstance(scene, str):
        texts.append(scene)
    notes = patch.get("notes")
    if isinstance(notes, str):
        texts.append(notes)
    elif isinstance(notes, list):
        texts.extend(item for item in notes if isinstance(item, str))
    for text in texts:
        refs.extend(match.group(0) for match in _ENTITY_LIKE_SPAN.finditer(text))
    clocks = patch.get("clocks")
    if isinstance(clocks, dict):
        for key in clocks:
            if not isinstance(key, str):
                continue
            if " " in key.strip() or _ENTITY_LIKE_SPAN.search(key):
                refs.append(key)
    return refs


def _manuscript_scene_labels(blueprint: dict) -> set[str]:
    from services.play.gm.entity_registry import normalize_entity_name

    labels: set[str] = set()
    for session in blueprint.get("sessions") or []:
        if not isinstance(session, dict):
            continue
        for scene in session.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            for field in ("name", "location"):
                key = normalize_entity_name(str(scene.get(field) or ""))
                if key:
                    labels.add(key)
    return labels


_CHARACTER_MECHANICAL_FIELDS = frozenset({"hp", "max_hp", "initiative"})
_CHARACTER_NARRATIVE_FIELDS = frozenset({"notes", "goal", "appearance"})


_QUEST_FIELDS = frozenset({"progress", "notes", "status"})
# Types already passed to create_event by the mock GM, live-tool tests, or the tool default.
_CREATE_EVENT_TYPES = frozenset({"narration", "player_action", "scripted", "note", "beat"})


def _quest_patch_error(fields: dict) -> dict | None:
    """Reject quest keys outside the small structural allowlist."""
    unknown = [key for key in fields if key not in _QUEST_FIELDS]
    if unknown:
        shown = ", ".join(f"'{key}'" for key in unknown)
        label = "Field" if len(unknown) == 1 else "Fields"
        verb = "is" if len(unknown) == 1 else "are"
        return {
            "ok": False,
            "error": "unknown_field",
            "message": f"{label} {shown} {verb} not an allowed quest field.",
        }
    for key, value in fields.items():
        if key == "progress":
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                return {
                    "ok": False,
                    "error": "invalid_field",
                    "message": "Field 'progress' must be a number or string.",
                }
        elif not isinstance(value, str):
            return {
                "ok": False,
                "error": "invalid_field",
                "message": f"Field '{key}' must be a string.",
            }
    return None


def _character_patch_error(fields: dict) -> dict | None:
    """Reject character patches that are not on the narrative allowlist."""
    mechanical = [key for key in fields if key in _CHARACTER_MECHANICAL_FIELDS]
    if mechanical:
        shown = ", ".join(f"'{key}'" for key in mechanical)
        label = "field" if len(mechanical) == 1 else "fields"
        return {
            "ok": False,
            "error": "mechanical_field",
            "message": (
                f"Mechanical {label} {shown} cannot be changed with update_character."
            ),
        }
    unknown = [key for key in fields if key not in _CHARACTER_NARRATIVE_FIELDS]
    if unknown:
        shown = ", ".join(f"'{key}'" for key in unknown)
        label = "Field" if len(unknown) == 1 else "Fields"
        verb = "is" if len(unknown) == 1 else "are"
        return {
            "ok": False,
            "error": "unknown_field",
            "message": f"{label} {shown} {verb} not on the character narrative allowlist.",
        }
    for key, value in fields.items():
        if not isinstance(value, str):
            return {
                "ok": False,
                "error": "invalid_field",
                "message": f"Field '{key}' must be a string.",
            }
    return None


def _reject_unregistered_world_refs(ctx: ToolContext, patch: dict) -> dict | None:
    """Reject the whole patch when it would canonize an unknown or ambiguous name.

    location and npc_flags are entity references. scene, notes, and clocks may
    carry color, but an entity-like name there is the same gate. A manuscript
    scene label is a beat, not a new Planned Entity, so it may stay in those
    free-form fields.
    """
    from services.play.gm.entity_registry import (
        build_entity_registry,
        entity_reference_error,
        normalize_entity_name,
    )

    blueprint = _campaign_blueprint(ctx)
    registry = build_entity_registry(blueprint)
    for ref in _world_entity_refs(patch):
        problem = entity_reference_error(registry, ref)
        if problem:
            return problem
    scene_labels = _manuscript_scene_labels(blueprint)
    for ref in _freeform_entity_refs(patch):
        problem = entity_reference_error(registry, ref)
        if problem is None:
            continue
        if (
            problem.get("error") == "unknown_entity"
            and normalize_entity_name(ref) in scene_labels
        ):
            continue
        return problem
    return None


def _lookup_counts_as_rag_hit(tool_results: list) -> bool:
    """A lookup counts only when it succeeded and Retrieval Weak is not set.

    Tool success alone must not relabel a soft-filled DC as book-backed.
    """
    for item in tool_results or []:
        if not isinstance(item, dict) or item.get("name") != "lookup_rules":
            continue
        outer = item.get("result") if isinstance(item.get("result"), dict) else {}
        if not outer.get("ok"):
            continue
        inner = outer.get("result") if isinstance(outer.get("result"), dict) else {}
        if inner.get("retrieval_weak"):
            continue
        return True
    return False


def execute_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    args = args or {}
    lookup_record = None
    if name == "lookup_rules":
        from services.play.gm.rag_context import lookup_rules_outcome
        from services.play.gm.turn_trace import retrieval_record_from_excerpts

        query = (args.get("query") or "").strip()
        outcome = lookup_rules_outcome(
            book_id=ctx.book_id,
            query=query,
            top_k=4,
            retrieve_fn=ctx.retrieve_fn,
            system_preset=_system_preset_for_session(ctx),
        )
        lookup_record = retrieval_record_from_excerpts(
            outcome["excerpts"],
            retrieval_weak=bool(outcome["retrieval_weak"]),
            reason=outcome.get("reason"),
        )
        out = {
            "ok": True,
            "result": {
                "excerpts": outcome["excerpts"],
                "query": query,
                "retrieval_weak": outcome["retrieval_weak"],
                "reason": outcome["reason"],
                "scores": outcome["scores"],
                "instruction": outcome["instruction"],
            },
        }
        if "decision" in outcome:
            out["result"]["decision"] = outcome.get("decision")
    elif name == "request_roll":
        if ctx.purpose == "roll_resolution":
            out = {"ok": False, "error": "cannot issue a Roll Call during roll resolution"}
        elif ctx.state.get("pending_check"):
            out = {"ok": False, "error": "a Roll Call is already pending"}
        else:
            character_id = (args.get("character_id") or ctx.actor_character_id or "").strip()
            if not character_id:
                out = {"ok": False, "error": "character_id required"}
            elif not _character_claimed_in_session(ctx, character_id):
                out = {"ok": False, "error": "character is not claimed in this session"}
            elif gate := _combat_roll_gate(ctx, character_id, args):
                out = gate
            else:
                from services.play.gm.combat import looks_like_initiative_roll
                from services.play.gm.mechanics_profile import normalize_roll_call

                rule = (args.get("success_rule") or "meet_or_beat").strip()
                if rule not in {"meet_or_beat", "roll_under"}:
                    rule = "meet_or_beat"
                skill = (args.get("skill") or "check").strip() or "check"
                reason = (args.get("reason") or "").strip()
                preset = _system_preset_for_session(ctx)
                sheet = _actor_sheet_dict(ctx, character_id)
                rag_hit = _lookup_counts_as_rag_hit(ctx.tool_results)
                # Initiative compares totals between combatants — never a DC.
                if looks_like_initiative_roll(skill, reason):
                    normalized = normalize_roll_call(
                        skill=skill,
                        notation=args.get("notation"),
                        modifier=_optional_int(args.get("modifier")),
                        dc=None,
                        reason=reason,
                        system_preset=preset,
                        actor_sheet=sheet,
                        rag_hit=rag_hit,
                    )
                    normalized["dc"] = None
                    normalized["dc_source"] = "initiative"
                else:
                    normalized = normalize_roll_call(
                        skill=skill,
                        notation=args.get("notation"),
                        modifier=_optional_int(args.get("modifier")),
                        dc=_optional_int(args.get("dc")),
                        reason=reason,
                        system_preset=preset,
                        actor_sheet=sheet,
                        rag_hit=rag_hit,
                    )
                alts = args.get("alternatives")
                if isinstance(alts, list):
                    cleaned_alts = []
                    for alt in alts:
                        if not isinstance(alt, dict):
                            continue
                        a = dict(alt)
                        alt_skill = (a.get("skill") or skill).strip()
                        declared_dc = a.get("dc") is not None
                        if looks_like_initiative_roll(alt_skill, a.get("reason") or reason):
                            a_norm = normalize_roll_call(
                                skill=alt_skill,
                                notation=a.get("notation") or normalized["notation"],
                                modifier=_optional_int(a.get("modifier")),
                                dc=None,
                                reason=a.get("reason") or reason,
                                system_preset=preset,
                                actor_sheet=sheet,
                                rag_hit=rag_hit,
                            )
                            a_norm["dc"] = None
                            a_norm["dc_source"] = "initiative"
                        else:
                            a_norm = normalize_roll_call(
                                skill=alt_skill,
                                notation=a.get("notation") or normalized["notation"],
                                modifier=_optional_int(a.get("modifier")),
                                dc=_optional_int(a.get("dc")) if declared_dc else None,
                                reason=a.get("reason") or reason,
                                system_preset=preset,
                                actor_sheet=sheet,
                                rag_hit=rag_hit,
                            )
                            if not declared_dc:
                                a_norm["dc"] = normalized.get("dc")
                                a_norm["dc_source"] = normalized.get("dc_source")
                        cleaned_alts.append(
                            {
                                "skill": a_norm["skill"],
                                "notation": a_norm["notation"],
                                "modifier": a_norm["modifier"],
                                "dc": a_norm["dc"],
                                "dc_source": a_norm.get("dc_source"),
                            }
                        )
                    args = {**args, "alternatives": cleaned_alts}
                pending = {
                    "id": str(uuid.uuid4()),
                    "character_id": character_id,
                    "skill": normalized["skill"],
                    "notation": normalized["notation"],
                    "modifier": normalized["modifier"],
                    "dc": normalized["dc"],
                    "success_rule": rule,
                    "reason": reason,
                    "ability": normalized.get("ability"),
                    "dc_source": normalized.get("dc_source"),
                    "skill_source": normalized.get("skill_source"),
                    "rag_hit": rag_hit,
                }
                attach_roll_alternatives(pending, args)
                ctx.state["pending_check"] = pending
                ctx.append_event("roll_requested", pending, target_id=character_id)
                ctx.persist_state()
                out = {"ok": True, "result": pending}
    elif name == "roll_dice":
        n, sides, mod = _parse_notation(args.get("notation") or "1d20")
        rolls = [ctx.dice_rng(sides) for _ in range(n)]
        total = sum(rolls) + mod
        result = {
            "notation": args.get("notation") or f"{n}d{sides}",
            "rolls": rolls,
            "modifier": mod,
            "total": total,
            "reason": args.get("reason") or "",
        }
        ctx.state["last_dice"] = result
        ctx.append_event("dice_result", result)
        ctx.persist_state()
        out = {"ok": True, "result": result}
    elif name == "perform_check":
        mod = int(args.get("modifier") or 0)
        roll = ctx.dice_rng(20)
        total = roll + mod
        dc = args.get("dc")
        success = None if dc is None else total >= int(dc)
        result = {
            "skill": args.get("skill") or "check",
            "roll": roll,
            "modifier": mod,
            "total": total,
            "dc": dc,
            "success": success,
        }
        ctx.state["last_dice"] = result
        ctx.append_event("check_result", result)
        ctx.persist_state()
        out = {"ok": True, "result": result}
    elif name == "read_world_state":
        out = {"ok": True, "result": ctx.state}
    elif name == "update_world_state":
        patch = args.get("patch") or {}
        if isinstance(patch, str):
            try:
                patch = json.loads(patch)
            except json.JSONDecodeError:
                patch = {}
        if not isinstance(patch, dict):
            patch = {}
        rejected = _reject_unregistered_world_refs(ctx, patch)
        if rejected:
            out = rejected
        else:
            for key in ("scene", "location"):
                if key in patch and isinstance(patch[key], str):
                    ctx.state[key] = patch[key]
            if "npc_flags" in patch and isinstance(patch["npc_flags"], dict):
                ctx.state["npc_flags"].update(patch["npc_flags"])
            if "clocks" in patch and isinstance(patch["clocks"], dict):
                ctx.state["clocks"].update(patch["clocks"])
            if "notes" in patch:
                note = patch["notes"]
                if isinstance(note, list):
                    ctx.state["notes"].extend(note)
                elif isinstance(note, str):
                    ctx.state["notes"].append(note)
            ctx.append_event("world_updated", {"patch": patch})
            ctx.persist_state()
            out = {"ok": True, "result": ctx.state}
    elif name == "create_event":
        ev_type = args.get("type") or "narration"
        if not isinstance(ev_type, str) or ev_type not in _CREATE_EVENT_TYPES:
            shown = ev_type if isinstance(ev_type, str) and ev_type else "narration"
            out = {
                "ok": False,
                "error": "unknown_event_type",
                "message": f"Event type '{shown}' is not allowed.",
            }
        else:
            payload = args.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    payload = {"text": payload}
            if not isinstance(payload, dict):
                payload = {"value": payload}
            ctx.append_event(ev_type, payload)
            out = {"ok": True, "result": {"type": ev_type, "payload": payload}}
    elif name == "update_character":
        character_id = args.get("character_id")
        fields = args.get("fields") or {}
        if isinstance(fields, str):
            try:
                fields = json.loads(fields)
            except json.JSONDecodeError:
                fields = {}
        if not isinstance(fields, dict):
            fields = {}
        if not character_id:
            out = {"ok": False, "error": "character_id required"}
        else:
            char = (
                ctx.db.query(CampaignCharacter)
                .filter(
                    CampaignCharacter.id == character_id,
                    CampaignCharacter.campaign_id == ctx.gs.campaign_id,
                )
                .first()
            )
            if not char:
                out = {"ok": False, "error": "character not found in campaign"}
            else:
                if not _character_claimed_in_session(ctx, character_id):
                    out = {
                        "ok": False,
                        "error": "character is not claimed in this session",
                    }
                elif rejected := _character_patch_error(fields):
                    out = rejected
                else:
                    bucket = ctx.state["characters"].setdefault(character_id, {})
                    bucket.update(fields)
                    ctx.append_event(
                        "character_updated",
                        {"character_id": character_id, "fields": fields},
                        target_id=character_id,
                    )
                    ctx.persist_state()
                    out = {"ok": True, "result": bucket}
    elif name == "update_quest":
        raw_quest_id = args.get("quest_id")
        quest_id = raw_quest_id.strip() if isinstance(raw_quest_id, str) else ""
        fields = args.get("fields") or {}
        if isinstance(fields, str):
            try:
                fields = json.loads(fields)
            except json.JSONDecodeError:
                fields = {}
        if not quest_id:
            out = {
                "ok": False,
                "error": "invalid_quest",
                "message": "quest_id must be a non-empty string.",
            }
        elif not isinstance(fields, dict):
            out = {
                "ok": False,
                "error": "invalid_quest",
                "message": "fields must be an object.",
            }
        elif rejected := _quest_patch_error(fields):
            out = rejected
        else:
            bucket = ctx.state["quests"].setdefault(quest_id, {})
            bucket.update(fields)
            ctx.append_event("quest_updated", {"quest_id": quest_id, "fields": fields})
            ctx.persist_state()
            out = {"ok": True, "result": bucket}
    elif name == "write_memory":
        from services.play.memory import MemoryError, write_memory

        scope = args.get("scope") or "session"
        content = args.get("content") or ""
        char_id = args.get("character_id") or (
            ctx.actor_character_id if scope == "character_private" else None
        )
        if scope == "character_private" and char_id:
            if not _character_claimed_in_session(ctx, char_id):
                out = {
                    "ok": False,
                    "error": "character is not claimed in this session",
                }
                ctx.tool_results.append({"name": name, "args": args, "result": out})
                return out
        try:
            mem = write_memory(
                campaign_id=ctx.gs.campaign_id,
                game_session_id=ctx.gs.id,
                scope=scope,
                content=content,
                character_id=char_id,
                kind=args.get("kind"),
                db=ctx.db,
            )
            ctx.append_event(
                "memory_written",
                {
                    "scope": mem["scope"],
                    "character_id": mem.get("character_id"),
                    "memory_id": mem["id"],
                },
                target_id=mem.get("character_id"),
            )
            out = {"ok": True, "result": mem}
        except MemoryError as exc:
            out = {"ok": False, "error": exc.code, "message": exc.message}
    elif name == "begin_combat":
        out = _tool_begin_combat(ctx, args)
    elif name == "set_combatant_initiative":
        out = _tool_set_initiative(ctx, args)
    elif name == "next_turn":
        out = _tool_next_turn(ctx, args)
    elif name == "apply_harm":
        out = _tool_apply_harm(ctx, args, heal=False)
    elif name == "apply_heal":
        out = _tool_apply_harm(ctx, args, heal=True)
    elif name == "update_combatant":
        out = _tool_update_combatant(ctx, args)
    elif name == "end_combat":
        out = _tool_end_combat(ctx, args)
    else:
        out = {"ok": False, "error": f"unknown tool {name}"}

    entry = {"name": name, "args": args, "result": out}
    if lookup_record is not None:
        entry["retrieval"] = lookup_record
    ctx.tool_results.append(entry)
    return out


def _tool_begin_combat(ctx: ToolContext, args: dict) -> dict:
    from services.play.gm.combat import (
        append_combat_log,
        dedupe_combatants,
        empty_combatant,
        normalize_combat_side,
        normalize_combatant_name,
        parse_jsonish,
        parse_pc_sides,
    )

    if isinstance(ctx.state.get("combat"), dict) and ctx.state["combat"].get("status") == "active":
        return {"ok": False, "error": "a Combat Encounter is already active"}

    side_map = parse_pc_sides(args.get("pc_sides") if args.get("pc_sides") is not None else args.get("sides"))

    combatants: list[dict] = []
    pc_ids: set[str] = set()
    pc_names: set[str] = set()
    seated = (
        ctx.db.query(SessionPlayer)
        .filter(SessionPlayer.game_session_id == ctx.gs.id)
        .all()
    )
    for sp in seated:
        if not sp.character_id:
            continue
        char = (
            ctx.db.query(CampaignCharacter)
            .filter(CampaignCharacter.id == sp.character_id)
            .first()
        )
        name = char.display_name if char else "Hero"
        bucket = (ctx.state.get("characters") or {}).get(sp.character_id) or {}
        hp = bucket.get("hp")
        max_hp = bucket.get("max_hp", hp)
        side = "party"
        if sp.character_id in side_map:
            side = side_map[sp.character_id]
        elif name in side_map:
            side = side_map[name]
        elif normalize_combatant_name(name) in {
            normalize_combatant_name(k) for k in side_map
        }:
            for key, val in side_map.items():
                if normalize_combatant_name(key) == normalize_combatant_name(name):
                    side = val
                    break
        combatants.append(
            empty_combatant(
                name=name,
                kind="pc",
                character_id=sp.character_id,
                side=side,
                hp=_optional_int(hp),
                max_hp=_optional_int(max_hp),
            )
        )
        pc_ids.add(sp.character_id)
        pc_names.add(normalize_combatant_name(name))

    npcs = parse_jsonish(args.get("npcs"), default=[]) or []
    if isinstance(npcs, dict):
        npcs = [npcs]
    if not isinstance(npcs, list):
        npcs = []
    for raw in npcs:
        if isinstance(raw, str):
            nkey = normalize_combatant_name(raw)
            if nkey in pc_names:
                continue  # do not duplicate a claimed PC via npcs
            combatants.append(empty_combatant(name=raw, kind="npc", side="opposition"))
            continue
        if not isinstance(raw, dict):
            continue
        npc_name = (raw.get("name") or "Enemy").strip() or "Enemy"
        npc_cid = (raw.get("character_id") or "").strip() or None
        if npc_cid and npc_cid in pc_ids:
            continue
        if normalize_combatant_name(npc_name) in pc_names:
            continue
        combatants.append(
            empty_combatant(
                name=npc_name,
                kind="npc",
                side=normalize_combat_side(raw.get("side"), default="opposition"),
                hp=_optional_int(raw.get("hp")),
                max_hp=_optional_int(raw.get("max_hp")),
                notes=(raw.get("notes") or "")[:240],
            )
        )

    combatants = dedupe_combatants(combatants)
    if not combatants:
        return {"ok": False, "error": "no combatants to start combat"}

    combat = {
        "id": str(uuid.uuid4()),
        "status": "active",
        "round": 1,
        "turn_index": 0,
        "combatants": combatants,
        "log": [],
    }
    reason = (args.get("reason") or "").strip()
    if reason:
        append_combat_log(combat, reason, actor="gm")
    ctx.state["combat"] = combat
    ctx.append_event("combat_started", combat)
    ctx.persist_state()
    return {"ok": True, "result": combat}


def _tool_set_initiative(ctx: ToolContext, args: dict) -> dict:
    from services.play.gm.combat import find_combatant, ordered_combatants

    combat = ctx.state.get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return {"ok": False, "error": "no active Combat Encounter"}
    combatant = find_combatant(combat, args.get("combatant_id") or args.get("name"))
    if not combatant:
        return {"ok": False, "error": "combatant not found"}
    init = args.get("initiative")
    try:
        combatant["initiative"] = float(init) if init is not None and init != "" else None
        if combatant["initiative"] is not None and combatant["initiative"] == int(combatant["initiative"]):
            combatant["initiative"] = int(combatant["initiative"])
    except (TypeError, ValueError):
        return {"ok": False, "error": "initiative must be a number"}
    # Reset turn pointer to start of ordered list after initiatives change
    ordered = ordered_combatants(combat)
    combat["combatants"] = ordered
    combat["turn_index"] = 0
    ctx.append_event(
        "combatant_updated",
        {"combatant_id": combatant["id"], "fields": {"initiative": combatant["initiative"]}},
        target_id=combatant.get("character_id"),
    )
    ctx.persist_state()
    return {"ok": True, "result": combatant}


def _tool_next_turn(ctx: ToolContext, args: dict) -> dict:
    from services.play.gm.combat import append_combat_log, current_combatant, ordered_combatants

    combat = ctx.state.get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return {"ok": False, "error": "no active Combat Encounter"}
    ordered = ordered_combatants(combat)
    if not ordered:
        return {"ok": False, "error": "no combatants"}
    combat["combatants"] = ordered
    prev = current_combatant(combat)
    summary = (args.get("summary") or "").strip()
    if summary:
        append_combat_log(combat, summary, actor=(prev or {}).get("name") or "")
    nxt = (int(combat.get("turn_index") or 0) + 1) % len(ordered)
    if nxt == 0:
        combat["round"] = int(combat.get("round") or 1) + 1
    combat["turn_index"] = nxt
    current = ordered[nxt]
    payload = {
        "round": combat["round"],
        "turn_index": combat["turn_index"],
        "combatant": current,
    }
    ctx.append_event("combat_turn", payload, target_id=current.get("character_id"))
    ctx.persist_state()
    return {"ok": True, "result": payload}


def _tool_apply_harm(ctx: ToolContext, args: dict, *, heal: bool) -> dict:
    from services.play.gm.combat import append_combat_log, find_combatant

    combat = ctx.state.get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return {"ok": False, "error": "no active Combat Encounter"}
    combatant = find_combatant(combat, args.get("combatant_id") or args.get("name"))
    if not combatant:
        return {"ok": False, "error": "combatant not found"}
    amount = _optional_int(args.get("amount"))
    if amount is None or amount < 0:
        return {"ok": False, "error": "amount must be a non-negative int"}
    resource = (args.get("resource") or "").strip()
    if resource:
        resources = combatant.setdefault("resources", {})
        current = _optional_int(resources.get(resource)) or 0
        resources[resource] = max(0, current - amount) if heal else current + amount
        field_patch = {"resources": {resource: resources[resource]}}
    else:
        current = _optional_int(combatant.get("hp"))
        if current is None:
            current = 0
        if heal:
            new_hp = current + amount
            max_hp = _optional_int(combatant.get("max_hp"))
            if max_hp is not None:
                new_hp = min(new_hp, max_hp)
        else:
            new_hp = max(0, current - amount)
        combatant["hp"] = new_hp
        field_patch = {"hp": new_hp}
        char_id = combatant.get("character_id")
        if char_id:
            bucket = ctx.state.setdefault("characters", {}).setdefault(char_id, {})
            bucket["hp"] = new_hp
            if combatant.get("max_hp") is not None:
                bucket["max_hp"] = combatant["max_hp"]
    summary = (args.get("summary") or "").strip()
    verb = "healed" if heal else "harmed"
    append_combat_log(
        combat,
        summary or f"{combatant.get('name')} {verb} by {amount}",
        actor=combatant.get("name") or "",
    )
    ctx.append_event(
        "combatant_updated",
        {"combatant_id": combatant["id"], "fields": field_patch, "heal": heal, "amount": amount},
        target_id=combatant.get("character_id"),
    )
    ctx.persist_state()
    return {"ok": True, "result": combatant}


def _tool_update_combatant(ctx: ToolContext, args: dict) -> dict:
    from services.play.gm.combat import find_combatant, parse_jsonish

    combat = ctx.state.get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return {"ok": False, "error": "no active Combat Encounter"}
    combatant = find_combatant(combat, args.get("combatant_id") or args.get("name"))
    if not combatant:
        return {"ok": False, "error": "combatant not found"}
    fields = parse_jsonish(args.get("fields"), default={}) or {}
    if not isinstance(fields, dict):
        fields = {}
    patched = {}
    if "notes" in fields and isinstance(fields["notes"], str):
        combatant["notes"] = fields["notes"][:240]
        patched["notes"] = combatant["notes"]
    if "side" in fields and fields["side"] in {"party", "opposition", "neutral"}:
        combatant["side"] = fields["side"]
        patched["side"] = combatant["side"]
    if "status" in fields:
        status = fields["status"]
        if isinstance(status, str):
            status = [status]
        if isinstance(status, list):
            combatant["status"] = [str(s)[:40] for s in status][:12]
            patched["status"] = combatant["status"]
    if "resources" in fields and isinstance(fields["resources"], dict):
        combatant.setdefault("resources", {}).update(fields["resources"])
        patched["resources"] = combatant["resources"]
    ctx.append_event(
        "combatant_updated",
        {"combatant_id": combatant["id"], "fields": patched},
        target_id=combatant.get("character_id"),
    )
    ctx.persist_state()
    return {"ok": True, "result": combatant}


def _tool_end_combat(ctx: ToolContext, args: dict) -> dict:
    from services.play.gm.combat import append_combat_log

    combat = ctx.state.get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return {"ok": False, "error": "no active Combat Encounter"}
    summary = (args.get("summary") or "").strip()
    if summary:
        append_combat_log(combat, summary, actor="gm")
    snapshot = {**combat, "status": "ended"}
    ctx.append_event("combat_ended", snapshot)
    ctx.state["combat"] = None
    if summary:
        notes = ctx.state.setdefault("notes", [])
        notes.append(f"Combat ended: {summary}"[:240])
    ctx.persist_state()
    return {"ok": True, "result": snapshot}
