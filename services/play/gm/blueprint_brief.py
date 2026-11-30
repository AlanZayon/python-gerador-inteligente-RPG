"""Deterministic Blueprint Brief for one GM turn.

Scene linkage selects planned entities named by the current manuscript
scene. Unmatched turns stay thin and do not invent relationships.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any

# Builder identity recorded on each GM turn. Bump when the brief template changes.
BLUEPRINT_BRIEF_VERSION = "1"

_DEFAULT_MAX_CHARS = 4000
_PROTECTED_KEYS = {"name", "title", "linkage"}
_SECRET_TOKEN_RE = re.compile(r"[A-Z0-9][A-Z0-9_-]{3,}")
_OVERVIEW_MAX = 500
_HOOK_MAX = 400


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().casefold())


def _as_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, dict):
            text = _as_str(item.get("name") or item.get("decision") or item.get("question"))
        else:
            text = _as_str(item)
        if text:
            out.append(text)
    return out


def _mentioned(name: str, blob: str) -> bool:
    needle = _norm(name)
    return len(needle) >= 4 and needle in blob


def _phrase_in(needle: str, haystack: str) -> bool:
    """Whole-phrase match. A shorter fragment of the planned label does not count."""
    if len(needle) < 4 or not haystack:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def _signals_match(left: str, right: str) -> bool:
    a, b = _norm(left), _norm(right)
    if len(a) < 4 or len(b) < 4:
        return False
    return a == b or a in b or b in a


def _session_number(session: dict[str, Any], index: int) -> int:
    try:
        return int(session.get("number"))
    except (TypeError, ValueError):
        return index + 1


def _scene_matches(scene: dict[str, Any], scene_text: str, location_text: str) -> bool:
    """Link only when state names the planned scene, not when a fragment sits inside it."""
    planned = (_as_str(scene.get("name")), _as_str(scene.get("location")))
    for signal in (scene_text, location_text):
        sig = _norm(signal)
        if len(sig) < 4:
            continue
        for candidate in planned:
            cand = _norm(candidate)
            if len(cand) < 4:
                continue
            if sig == cand or _phrase_in(cand, sig):
                return True
    return False


def _match_scene(
    blueprint: dict[str, Any], state: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    scene_text = _as_str(state.get("scene"))
    location_text = _as_str(state.get("location"))
    hits: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    for index, session in enumerate(_dicts(blueprint.get("sessions"))):
        for scene_index, scene in enumerate(_dicts(session.get("scenes"))):
            if _scene_matches(scene, scene_text, location_text):
                hits.append((_session_number(session, index), scene_index, session, scene))
    if not hits:
        return None
    hits.sort(key=lambda item: (item[0], item[1]))
    return hits[0][2], hits[0][3]


def _session_blob(session: dict[str, Any], scene: dict[str, Any]) -> str:
    parts: list[str] = [
        _as_str(session.get("title")),
        _as_str(session.get("dramatic_function")),
        _as_str(scene.get("name")),
        _as_str(scene.get("location")),
        _as_str(scene.get("purpose")),
    ]
    parts.extend(_strings(session.get("objectives")))
    parts.extend(_strings(session.get("choices")))
    parts.extend(_strings(scene.get("npcs")))
    return _norm(" ".join(part for part in parts if part))


def _blueprint_has_plan(blueprint: dict[str, Any]) -> bool:
    if _as_str(blueprint.get("title")) or _as_str(blueprint.get("premise")):
        return True
    for key in (
        "npcs",
        "locations",
        "factions",
        "fronts",
        "mysteries",
        "sessions",
        "secrets_gm",
        "stakes",
        "central_conflict",
    ):
        if blueprint.get(key):
            return True
    return False


def _campaign_identity(blueprint: dict[str, Any]) -> dict[str, str]:
    return {
        "title": _as_str(blueprint.get("title")),
        "premise": _as_str(blueprint.get("premise")),
        "tone": _as_str(blueprint.get("tone")),
    }


def _empty_collections() -> dict[str, Any]:
    return {
        "current_session": None,
        "current_scene": None,
        "relevant_entities": {"npcs": [], "locations": [], "factions": []},
        "active_story_elements": {"fronts": [], "mysteries": []},
        "constraints": [],
        "gm_private": {"secrets": [], "npc_secrets": []},
    }


def _public_npc(npc: dict[str, Any]) -> dict[str, str]:
    return {
        "name": _as_str(npc.get("name")),
        "role": _as_str(npc.get("role")),
        "want": _as_str(npc.get("want")),
    }


def _select_scene(
    blueprint: dict[str, Any], session: dict[str, Any], scene: dict[str, Any]
) -> dict[str, Any]:
    blob = _session_blob(session, scene)
    scene_npc_names = {_norm(name) for name in _strings(scene.get("npcs"))}
    npcs = []
    npc_secrets = []
    for npc in _dicts(blueprint.get("npcs")):
        name = _as_str(npc.get("name"))
        if not name:
            continue
        if _norm(name) in scene_npc_names or _mentioned(name, blob):
            npcs.append(_public_npc(npc))
            secret = _as_str(npc.get("secret"))
            if secret:
                npc_secrets.append({"name": name, "secret": secret})
    npcs.sort(key=lambda item: _norm(item["name"]))
    npc_secrets.sort(key=lambda item: _norm(item["name"]))

    scene_location = _as_str(scene.get("location"))
    locations = []
    for loc in _dicts(blueprint.get("locations")):
        name = _as_str(loc.get("name"))
        if not name:
            continue
        if _signals_match(name, scene_location) or _mentioned(name, blob):
            locations.append(
                {
                    "name": name,
                    "function": _as_str(loc.get("function")),
                    "senses": _as_str(loc.get("senses")),
                }
            )
    locations.sort(key=lambda item: _norm(item["name"]))

    factions = []
    for fac in _dicts(blueprint.get("factions")):
        name = _as_str(fac.get("name"))
        if name and _mentioned(name, blob):
            factions.append({"name": name, "want": _as_str(fac.get("want"))})
    factions.sort(key=lambda item: _norm(item["name"]))

    fronts = []
    for front in _dicts(blueprint.get("fronts")):
        name = _as_str(front.get("name"))
        if name and _mentioned(name, blob):
            fronts.append(
                {
                    "name": name,
                    "impulse": _as_str(front.get("impulse")),
                    "doom": _as_str(front.get("doom")),
                }
            )
    fronts.sort(key=lambda item: _norm(item["name"]))

    mysteries = []
    mystery_truths = []
    for mystery in _dicts(blueprint.get("mysteries")):
        question = _as_str(mystery.get("question"))
        if question and _mentioned(question, blob):
            mysteries.append({"question": question})
            truth = _as_str(mystery.get("truth"))
            if truth:
                mystery_truths.append({"question": question, "truth": truth})
    mysteries.sort(key=lambda item: _norm(item["question"]))
    mystery_truths.sort(key=lambda item: _norm(item["question"]))

    secrets = [_as_str(item) for item in (blueprint.get("secrets_gm") or [])]
    secrets = [item for item in secrets if item]

    constraints = []
    stakes = _as_str(blueprint.get("stakes"))
    if stakes:
        constraints.append(stakes)

    index = _dicts(blueprint.get("sessions")).index(session) if session in _dicts(
        blueprint.get("sessions")
    ) else 0
    return {
        "linkage": "scene",
        "campaign": _campaign_identity(blueprint),
        "current_session": {
            "number": _session_number(session, index),
            "title": _as_str(session.get("title")),
            "objectives": _strings(session.get("objectives")),
        },
        "current_scene": {
            "name": _as_str(scene.get("name")),
            "location": scene_location,
            "purpose": _as_str(scene.get("purpose")),
        },
        "relevant_entities": {
            "npcs": npcs,
            "locations": locations,
            "factions": factions,
        },
        "active_story_elements": {"fronts": fronts, "mysteries": mysteries},
        "constraints": constraints,
        "gm_private": {
            "secrets": secrets,
            "npc_secrets": npc_secrets,
            "mystery_truths": mystery_truths,
        },
    }


def _budget(explicit: int | None) -> int:
    if explicit is not None:
        try:
            return max(1, int(explicit))
        except (TypeError, ValueError):
            return _DEFAULT_MAX_CHARS
    raw = os.getenv("BLUEPRINT_BRIEF_MAX_CHARS", "").strip()
    if not raw:
        return _DEFAULT_MAX_CHARS
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_CHARS


def _encoded_len(brief: dict[str, Any]) -> int:
    return len(json.dumps(brief, ensure_ascii=False))


def _clip_text(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit == 1:
        return "…"
    return text[: limit - 1].rstrip() + "…"


def _clip_strings(node: Any, limit: int) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, str):
                if key not in _PROTECTED_KEYS:
                    node[key] = _clip_text(value, limit)
            else:
                _clip_strings(value, limit)
    elif isinstance(node, list):
        for item in node:
            _clip_strings(item, limit)


def _drop_one_tail(brief: dict[str, Any]) -> bool:
    """Drop one low-priority list item. Names and titles stay until lists are empty."""
    entities = brief.get("relevant_entities") or {}
    story = brief.get("active_story_elements") or {}
    private = brief.get("gm_private") or {}
    session = brief.get("current_session") or {}
    ordered = (
        private.get("mystery_truths"),
        private.get("npc_secrets"),
        private.get("secrets"),
        story.get("mysteries"),
        story.get("fronts"),
        entities.get("factions"),
        entities.get("locations"),
        session.get("objectives") if isinstance(session, dict) else None,
        brief.get("constraints"),
        entities.get("npcs"),
    )
    for bucket in ordered:
        if isinstance(bucket, list) and bucket:
            bucket.pop()
            return True
    return False


def _enforce_budget(brief: dict[str, Any], max_chars: int) -> dict[str, Any]:
    if _encoded_len(brief) <= max_chars:
        return brief
    for limit in (48, 24, 0):
        _clip_strings(brief, limit)
        if _encoded_len(brief) <= max_chars:
            return brief
    while _encoded_len(brief) > max_chars and _drop_one_tail(brief):
        continue
    return brief


def gm_secret_phrases(brief: dict[str, Any] | None) -> list[str]:
    """Phrases that must stay in private GM context."""
    private = (brief or {}).get("gm_private") or {}
    phrases: list[str] = []
    for item in private.get("secrets") or []:
        text = _as_str(item)
        if text:
            phrases.append(text)
    for item in private.get("npc_secrets") or []:
        if isinstance(item, dict):
            text = _as_str(item.get("secret"))
        else:
            text = _as_str(item)
        if text:
            phrases.append(text)
    for item in private.get("mystery_truths") or []:
        if isinstance(item, dict):
            text = _as_str(item.get("truth"))
            if text:
                phrases.append(text)
    phrases.sort(key=len, reverse=True)
    return phrases


def scrub_gm_secrets(text: str, brief: dict[str, Any] | None) -> str:
    """Remove GM Secret phrases and their distinctive tokens from public text."""
    cleaned = text or ""
    for phrase in gm_secret_phrases(brief):
        if phrase in cleaned:
            cleaned = cleaned.replace(phrase, "[redacted]")
        for token in _SECRET_TOKEN_RE.findall(phrase):
            if token in cleaned:
                cleaned = cleaned.replace(token, "[redacted]")
    return cleaned


def _clip_section(text: str, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    for sep in (". ", "! ", "? ", "; "):
        idx = cut.rfind(sep)
        if idx > max_chars // 2:
            return cut[: idx + 1].strip()
    return cut.rstrip(" ,;:") + "…"


def _overview_and_hook_from_manuscript(manuscript: str) -> tuple[str, str]:
    from services.campaign_parse import parse_campaign

    parsed = parse_campaign(manuscript)
    overview = ""
    hook = ""
    for sec in parsed.get("sections") or []:
        body = (sec.get("content") or "").strip()
        if not body:
            continue
        if sec.get("type") == "overview" and not overview:
            overview = body
        elif sec.get("type") == "hook" and not hook:
            hook = body
    return overview, hook


def _overview_from_blueprint(blueprint: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("premise", "central_conflict", "stakes", "thematic_question"):
        val = _as_str(blueprint.get(key))
        if val and val not in parts:
            parts.append(val)
    return " ".join(parts)


def _hook_from_blueprint(blueprint: dict[str, Any]) -> str:
    session: dict[str, Any] = {}
    for raw in _dicts(blueprint.get("sessions")):
        session = raw
        break
    scenes = _dicts(session.get("scenes")) if session else []
    if scenes:
        scene = scenes[0]
        bits = [
            _as_str(scene.get("name")),
            _as_str(scene.get("location")),
            _as_str(scene.get("purpose")),
        ]
        bits = [bit for bit in bits if bit]
        if bits:
            return ". ".join(bits)
    title = _as_str(session.get("title")) if session else ""
    objectives = _strings(session.get("objectives")) if session else []
    objective = objectives[0] if objectives else ""
    if title or objective:
        return ". ".join(part for part in (title, objective) if part)
    locations = _dicts(blueprint.get("locations"))
    if locations:
        loc = locations[0]
        return ". ".join(
            part
            for part in (
                _as_str(loc.get("name")),
                _as_str(loc.get("description") or loc.get("function") or loc.get("purpose")),
            )
            if part
        )
    return ""


def _opening_fields(blueprint: dict[str, Any], manuscript: str | None) -> dict[str, str]:
    overview_raw = ""
    hook_raw = ""
    if manuscript and manuscript.strip():
        overview_raw, hook_raw = _overview_and_hook_from_manuscript(manuscript)
    if not overview_raw:
        overview_raw = _overview_from_blueprint(blueprint)
    if not hook_raw:
        hook_raw = _hook_from_blueprint(blueprint)
    return {
        "overview": _clip_section(overview_raw, _OVERVIEW_MAX),
        "start_hook": _clip_section(hook_raw, _HOOK_MAX),
    }


def _first_planned_scene(
    blueprint: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for session in _dicts(blueprint.get("sessions")):
        scenes = _dicts(session.get("scenes"))
        if scenes:
            return session, scenes[0]
    return None


def _with_opening(brief: dict[str, Any], opening: dict[str, str]) -> dict[str, Any]:
    ordered: dict[str, Any] = {}
    for key in ("linkage", "campaign"):
        if key in brief:
            ordered[key] = brief[key]
    ordered["opening"] = opening
    for key, value in brief.items():
        if key not in ordered:
            ordered[key] = value
    return ordered


def load_manuscript_text(campaign: Any) -> str | None:
    """Manuscript text when object storage is configured; otherwise none."""
    if campaign is None or not getattr(campaign, "manuscript_s3_key", None):
        return None
    try:
        from services.s3_storage import fetch_s3_text, s3_configured

        if not s3_configured():
            return None
        return fetch_s3_text(campaign.manuscript_s3_key)
    except Exception:
        return None


def brief_turn_metadata(brief: dict[str, Any] | None) -> dict[str, Any]:
    """Version, content hash, and size of the brief. The brief itself stays out."""
    payload = brief if isinstance(brief, dict) else {}
    canonical = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    chars = len(canonical)
    return {
        "brief_version": BLUEPRINT_BRIEF_VERSION,
        "brief_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "brief_chars": chars,
        "brief_token_estimate": (chars + 3) // 4 if chars else 0,
    }


def build_blueprint_brief(
    blueprint: dict[str, Any] | None,
    state: dict[str, Any] | None = None,
    manuscript: str | None = None,
    *,
    mode: str = "gm_turn",
    max_chars: int | None = None,
) -> dict[str, Any]:
    """Return the serializable Blueprint Brief for this turn."""
    blueprint = blueprint if isinstance(blueprint, dict) else {}
    state = state if isinstance(state, dict) else {}
    opening = _opening_fields(blueprint, manuscript)
    if mode == "session_opening":
        matched = _first_planned_scene(blueprint)
        linkage_override = "opening" if matched else None
    else:
        matched = _match_scene(blueprint, state)
        linkage_override = None
    if matched is None:
        linkage = "thin" if _blueprint_has_plan(blueprint) else "absent"
        brief = {
            "linkage": linkage,
            "campaign": _campaign_identity(blueprint),
            **_empty_collections(),
        }
        secrets = [_as_str(item) for item in (blueprint.get("secrets_gm") or [])]
        brief["gm_private"]["secrets"] = [item for item in secrets if item]
    else:
        brief = _select_scene(blueprint, matched[0], matched[1])
        if linkage_override:
            brief["linkage"] = linkage_override
    brief = _with_opening(brief, opening)
    return _enforce_budget(brief, _budget(max_chars))
