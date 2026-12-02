"""Terminal Job completion requires a valid normalized Campaign Blueprint."""

from __future__ import annotations

from typing import Any

from services.campaign_schema import (
    normalize_plan,
    plan_is_structurally_complete,
    validate_plan_domain,
)

MISSING_BLUEPRINT = "missing_blueprint"
INVALID_BLUEPRINT = "invalid_blueprint"

_ERRORS = {
    MISSING_BLUEPRINT: "Campaign Blueprint is missing; the Job cannot be completed",
    INVALID_BLUEPRINT: "Campaign Blueprint is invalid; the Job cannot be completed",
}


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
