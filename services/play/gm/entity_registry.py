"""Entity Registry: Planned Entity names from the Campaign Blueprint.

Phase 1 identity is the normalized name. Ambiguous collisions are not members.
"""

from __future__ import annotations

from typing import Any


def normalize_entity_name(value: str) -> str:
    """Trim, casefold, and collapse internal whitespace. No fuzzy match."""
    return " ".join(value.split()).casefold()


def _label(raw: Any, field: str) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        return str(raw.get(field) or "").strip()
    return ""


def iter_planned_entity_names(blueprint: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Yield (kind, display name) for NPCs, locations, factions, fronts, and mysteries."""
    plan = blueprint if isinstance(blueprint, dict) else {}
    found: list[tuple[str, str]] = []
    for kind, key, field in (
        ("npc", "npcs", "name"),
        ("location", "locations", "name"),
        ("faction", "factions", "name"),
        ("front", "fronts", "name"),
        ("mystery", "mysteries", "question"),
    ):
        for raw in plan.get(key) or []:
            label = _label(raw, field)
            if label:
                found.append((kind, label))
    return found


def build_entity_registry(blueprint: dict[str, Any] | None) -> dict[str, list[str]]:
    """Map normalized name → Planned Entity rows that collapsed to it.

    More than one row means the reference is ambiguous and must fail closed.
    """
    registry: dict[str, list[str]] = {}
    for _kind, label in iter_planned_entity_names(blueprint):
        key = normalize_entity_name(label)
        if not key:
            continue
        registry.setdefault(key, []).append(label)
    return registry


def entity_reference_error(registry: dict[str, list[str]], raw: str) -> dict[str, Any] | None:
    """Structured rejection for an unknown or ambiguous entity reference."""
    key = normalize_entity_name(raw)
    matches = registry.get(key) or []
    if len(matches) > 1:
        return {
            "ok": False,
            "error": "ambiguous_entity",
            "message": (
                f"Ambiguous entity '{raw}' matches more than one Planned Entity."
            ),
        }
    if len(matches) != 1:
        return {
            "ok": False,
            "error": "unknown_entity",
            "message": f"Unknown entity '{raw}' is not in the Entity Registry.",
        }
    return None
