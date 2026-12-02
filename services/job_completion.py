"""Terminal Job completion requires a valid normalized Campaign Blueprint."""

from __future__ import annotations

import re
from typing import Any

from services.campaign_schema import (
    normalize_plan,
    plan_is_structurally_complete,
    planned_entity_name,
    validate_plan_domain,
)

MISSING_BLUEPRINT = "missing_blueprint"
INVALID_BLUEPRINT = "invalid_blueprint"
BLUEPRINT_CONTRADICTION = "blueprint_contradiction"
BLUEPRINT_CONTRADICTION_MESSAGE = (
    "Campaign Blueprint contradicts the final manuscript; the Job cannot be completed"
)

_ERRORS = {
    MISSING_BLUEPRINT: "Campaign Blueprint is missing; the Job cannot be completed",
    INVALID_BLUEPRINT: "Campaign Blueprint is invalid; the Job cannot be completed",
    BLUEPRINT_CONTRADICTION: BLUEPRINT_CONTRADICTION_MESSAGE,
}

_ENTITY_KEYS = ("npcs", "factions", "locations", "fronts")
_SESSION_REF = re.compile(
    r"(?i)\b(?:session|sess[aã]o|sesi[oó]n|sitzung|sessione|セッション|세션|回合|сессия)\s*(\d+)\b"
)
_NOT_ONLY = re.compile(r"(?i)\bnot only\s+$")
_OBVIOUS_NEGATION = re.compile(
    r"(?i)(?:\b(?:not|no|never|without|isn't|isnt|aren't|arent|wasn't|wasnt)\s+|n't\s+)$"
)


def _mentioned_outside_negation(name: str, text: str) -> bool:
    """True when the name appears somewhere other than an obvious negation."""
    needle = (name or "").strip().lower()
    if not needle:
        return False
    lower = (text or "").lower()
    start = 0
    while True:
        idx = lower.find(needle, start)
        if idx < 0:
            return False
        prefix = lower[max(0, idx - 40):idx]
        if _NOT_ONLY.search(prefix):
            return True
        if not _OBVIOUS_NEGATION.search(prefix):
            return True
        start = idx + len(needle)
    return False


def normalized_blueprint(seed: Any, complexity: str) -> dict[str, Any] | None:
    """Return a structurally complete normalized Blueprint, or None."""
    if not isinstance(seed, dict):
        return None
    domain_ok, _issues = validate_plan_domain(seed)
    if not domain_ok:
        return None
    normalized = normalize_plan(seed, complexity)
    if normalized is None:
        return None
    ok, _issues = plan_is_structurally_complete(normalized, complexity)
    if not ok:
        return None
    return normalized


def blueprint_failure(seed: Any, complexity: str) -> tuple[str, str] | None:
    """Return (code, message) when this seed must not complete a Job."""
    if normalized_blueprint(seed, complexity) is not None:
        return None
    code = MISSING_BLUEPRINT if seed is None else INVALID_BLUEPRINT
    return code, _ERRORS[code]


def plan_domain_failure(plan: Any) -> tuple[str, str] | None:
    """Return (code, message) when a present plan fails local domain validation.

    A missing plan stays a Blueprint absence, not a domain failure.
    """
    if not isinstance(plan, dict):
        return None
    ok, _issues = validate_plan_domain(plan)
    if ok:
        return None
    return INVALID_BLUEPRINT, _ERRORS[INVALID_BLUEPRINT]


def manuscript_alignment_issues(blueprint: Any, manuscript: str) -> list[str]:
    """Planned entities or manuscript sessions the final prose no longer carries."""
    if not isinstance(blueprint, dict):
        return []
    text = manuscript or ""
    issues: list[str] = []
    for key in _ENTITY_KEYS:
        for item in blueprint.get(key) or []:
            name = planned_entity_name(item)
            if name and not _mentioned_outside_negation(name, text):
                issues.append(f"Planned entity missing from manuscript: {name}")
    referenced = {int(match) for match in _SESSION_REF.findall(text)}
    for session in blueprint.get("sessions") or []:
        if not isinstance(session, dict):
            continue
        title = str(session.get("title") or "").strip()
        if title and _mentioned_outside_negation(title, text):
            continue
        try:
            number = int(session.get("number"))
        except (TypeError, ValueError):
            number = None
        if number is not None and number in referenced:
            continue
        label = title or (f"Session {number}" if number is not None else "session")
        issues.append(f"Manuscript session missing from manuscript: {label}")
    return issues


def blueprint_alignment_failure(blueprint: Any, manuscript: str) -> tuple[str, str] | None:
    """Return (code, message) when this manuscript contradicts the Blueprint."""
    if not isinstance(blueprint, dict):
        return None
    if manuscript_alignment_issues(blueprint, manuscript):
        return BLUEPRINT_CONTRADICTION, _ERRORS[BLUEPRINT_CONTRADICTION]
    return None
