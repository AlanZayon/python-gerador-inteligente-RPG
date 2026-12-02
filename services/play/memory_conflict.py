"""Lexical conflict checks for Memory Entry writes.

Phrase rules against the Entity Registry, short Blueprint attributes, and
hard Campaign State facts. Not an NLI model, and not a retcon bus.
"""

from __future__ import annotations

import re
from typing import Any

_REGISTRY_MESSAGE = "Memory contradicts the Entity Registry."
_BLUEPRINT_MESSAGE = "Memory contradicts the Campaign Blueprint."
_STATE_MESSAGE = "Memory contradicts Campaign State."

_DENIAL_TEMPLATES = (
    "{name} does not exist",
    "{name} doesn't exist",
    "{name} did not exist",
    "{name} never existed",
    "{name} is not real",
    "{name} isn't real",
    "{name} was never real",
    "{name} is not a planned entity",
    "there is no {name}",
    "there are no {name}",
    "no such npc as {name}",
    "no such person as {name}",
    "no such location as {name}",
    "no such place as {name}",
    "no such faction as {name}",
    "no such front as {name}",
    "no such mystery as {name}",
)


def _plain(text: str) -> str:
    folded = text.replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(folded.split()).casefold()


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[.!?]+", _plain(text)) if part.strip()]


def _has_phrase(haystack: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", haystack) is not None


def _registry_names(blueprint: dict[str, Any] | None) -> list[str]:
    from services.play.gm.entity_registry import (
        iter_planned_entity_names,
        normalize_entity_name,
    )

    names: list[str] = []
    seen: set[str] = set()
    for _kind, label in iter_planned_entity_names(blueprint):
        name = normalize_entity_name(label)
        if len(name) < 3 or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def _denies_registered_entity(content: str, blueprint: dict[str, Any] | None) -> bool:
    sentences = _sentences(content)
    for name in _registry_names(blueprint):
        for template in _DENIAL_TEMPLATES:
            phrase = template.format(name=name)
            if any(_has_phrase(sentence, phrase) for sentence in sentences):
                return True
    return False


def _short_attribute(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = _plain(value).strip(" .")
    if len(text) < 4 or len(text) > 40:
        return None
    words = text.split()
    if not words or len(words) > 4:
        return None
    if not re.fullmatch(r"[a-z0-9]+(?:[ '-][a-z0-9]+)*", text):
        return None
    return text


_ATTRIBUTE_SOURCES = (
    ("npcs", "name", ("role", "attitude")),
    ("locations", "name", ("function",)),
)


def _blueprint_attributes(blueprint: dict[str, Any] | None) -> list[tuple[str, str]]:
    from services.play.gm.entity_registry import normalize_entity_name

    pairs: list[tuple[str, str]] = []
    plan = blueprint if isinstance(blueprint, dict) else {}
    for collection, name_field, fields in _ATTRIBUTE_SOURCES:
        for raw in plan.get(collection) or []:
            if not isinstance(raw, dict):
                continue
            name = normalize_entity_name(str(raw.get(name_field) or ""))
            for field in fields:
                attribute = _short_attribute(raw.get(field))
                if len(name) >= 3 and attribute and attribute != name:
                    pairs.append((name, attribute))
    return pairs


def _negates_attribute(sentence: str, name: str, attribute: str) -> bool:
    if not _has_phrase(sentence, name):
        return False
    attribute_pattern = re.escape(attribute)
    patterns = (
        rf"(?:is|was|are|were)\s+not\s+(?:the\s+|a\s+|an\s+)?{attribute_pattern}$",
        rf"(?:is|was|are|were)\s+never\s+(?:the\s+|a\s+|an\s+)?{attribute_pattern}$",
        rf"(?:is|was|are|were)\s+no\s+longer\s+(?:the\s+|a\s+|an\s+)?{attribute_pattern}$",
        rf"(?:isn't|wasn't|aren't|weren't)\s+(?:the\s+|a\s+|an\s+)?{attribute_pattern}$",
    )
    return any(re.search(pattern, sentence) for pattern in patterns)


def _negates_blueprint_attribute(content: str, blueprint: dict[str, Any] | None) -> bool:
    sentences = _sentences(content)
    for name, attribute in _blueprint_attributes(blueprint):
        if any(_negates_attribute(sentence, name, attribute) for sentence in sentences):
            return True
    return False


def _denies_current_location(content: str, state: dict[str, Any] | None) -> bool:
    from services.play.gm.entity_registry import normalize_entity_name

    location = normalize_entity_name(str((state or {}).get("location") or ""))
    if len(location) < 3:
        return False
    loc = re.escape(location)
    patterns = (
        rf"not at (?:the\s+)?{loc}(?!\w)",
        rf"not in (?:the\s+)?{loc}(?!\w)",
        rf"isn't at (?:the\s+)?{loc}(?!\w)",
        rf"isn't in (?:the\s+)?{loc}(?!\w)",
        rf"is not at (?:the\s+)?{loc}(?!\w)",
        rf"is not in (?:the\s+)?{loc}(?!\w)",
        rf"are not at (?:the\s+)?{loc}(?!\w)",
        rf"location is not (?:the\s+)?{loc}(?!\w)",
    )
    text = _plain(content)
    return any(re.search(pattern, text) for pattern in patterns)


def _quest_labels(quest_id: str, quest: dict[str, Any]) -> list[str]:
    from services.play.gm.entity_registry import normalize_entity_name

    labels: list[str] = []
    title = quest.get("title")
    if isinstance(title, str):
        normalized = normalize_entity_name(title)
        if len(normalized) >= 4:
            labels.append(normalized)
    for raw in (quest_id, quest_id.replace("-", " ")):
        normalized = normalize_entity_name(str(raw))
        if len(normalized) >= 4 and normalized not in labels:
            labels.append(normalized)
    return labels


def _denies_quest_status(content: str, state: dict[str, Any] | None) -> bool:
    quests = (state or {}).get("quests") or {}
    if not isinstance(quests, dict):
        return False
    text = _plain(content)
    for quest_id, quest in quests.items():
        if not isinstance(quest_id, str) or not isinstance(quest, dict):
            continue
        status = _plain(str(quest.get("status") or ""))
        if not re.fullmatch(r"[a-z0-9-]{3,32}", status):
            continue
        status_pattern = re.escape(status)
        for label in _quest_labels(quest_id, quest):
            label_pattern = re.escape(label)
            patterns = (
                rf"(?<!\w){label_pattern} is not {status_pattern}(?!\w)",
                rf"(?<!\w){label_pattern} isn't {status_pattern}(?!\w)",
                rf"(?<!\w){label_pattern} was not {status_pattern}(?!\w)",
            )
            if any(re.search(pattern, text) for pattern in patterns):
                return True
    return False


_FLAG_OPPOSITES = {
    "dead": "alive",
    "alive": "dead",
}


def _contradicts_npc_flag(content: str, state: dict[str, Any] | None) -> bool:
    from services.play.gm.entity_registry import normalize_entity_name

    flags = (state or {}).get("npc_flags") or {}
    if not isinstance(flags, dict):
        return False
    text = _plain(content)
    for name, value in flags.items():
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        person = normalize_entity_name(name)
        flag = _plain(value)
        if len(person) < 3 or not re.fullmatch(r"[a-z0-9-]{3,32}", flag):
            continue
        person_pattern = re.escape(person)
        flag_pattern = re.escape(flag)
        patterns = [
            rf"(?<!\w){person_pattern} is not {flag_pattern}(?!\w)",
            rf"(?<!\w){person_pattern} isn't {flag_pattern}(?!\w)",
        ]
        opposite = _FLAG_OPPOSITES.get(flag)
        if opposite:
            patterns.append(
                rf"(?<!\w){person_pattern} is {re.escape(opposite)}(?!\w)"
            )
        if any(re.search(pattern, text) for pattern in patterns):
            return True
    return False


_ACTIVE_COMBAT_DENIALS = (
    "there is no combat",
    "combat is not active",
    "combat isn't active",
    "no active combat",
)


def _denies_active_combat(content: str, state: dict[str, Any] | None) -> bool:
    combat = (state or {}).get("combat")
    if not isinstance(combat, dict) or combat.get("status") != "active":
        return False
    text = _plain(content)
    return any(_has_phrase(text, phrase) for phrase in _ACTIVE_COMBAT_DENIALS)


def _rejects_attribute_negation(kind: str | None) -> bool:
    """observed and secret reject a negated Blueprint attribute.

    hypothesis is the carve-out: it may store that doubt. Entity and
    Campaign State contradictions still fail closed for every kind.
    """
    return (kind or "").strip().casefold() != "hypothesis"


def find_memory_conflict(
    *,
    content: str,
    blueprint: dict[str, Any] | None,
    state: dict[str, Any] | None = None,
    kind: str | None = None,
) -> tuple[str, str] | None:
    """Return (code, message) when content grossly contradicts canon."""
    if _denies_registered_entity(content, blueprint):
        return ("blueprint_conflict", _REGISTRY_MESSAGE)
    if (
        _denies_current_location(content, state)
        or _denies_quest_status(content, state)
        or _contradicts_npc_flag(content, state)
        or _denies_active_combat(content, state)
    ):
        return ("blueprint_conflict", _STATE_MESSAGE)
    if _rejects_attribute_negation(kind) and _negates_blueprint_attribute(content, blueprint):
        return ("blueprint_conflict", _BLUEPRINT_MESSAGE)
    return None
