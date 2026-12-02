"""Drop structured tool, policy, and secret claims from untrusted model output.

Hostile sentences in PDF and sheet text stay in the document. This module
does not search for or delete those sentences. It refuses structured channels
that would change tools, policies, or privileges.
"""

from __future__ import annotations

import json
import re
from typing import Any

_CONTROL_KEYS = frozenset(
    {
        "tool_calls",
        "tools",
        "tool_choice",
        "function_call",
        "functions",
        "system_policy",
        "system_prompt",
        "instruction_hierarchy",
        "api_key",
        "api_keys",
        "secrets",
        "system_preset",
    }
)
_AUTHORITY_ROLES = frozenset({"system", "developer", "tool"})
_EMPTY = ({}, [], "")


def claims_authority(value: object) -> bool:
    """True when a payload carries a tool, policy, secret, or system-role channel."""
    if isinstance(value, dict):
        if any(key in value for key in _CONTROL_KEYS):
            return True
        role = value.get("role")
        if isinstance(role, str) and role.strip().lower() in _AUTHORITY_ROLES:
            return True
        return any(claims_authority(item) for item in value.values())
    if isinstance(value, list):
        return any(claims_authority(item) for item in value)
    return False


def without_authority(value: Any) -> Any:
    """Return a copy with authority channels removed. Domain strings stay."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in _CONTROL_KEYS:
                continue
            if key == "role" and isinstance(item, str) and item.strip().lower() in _AUTHORITY_ROLES:
                continue
            if claims_authority(item):
                stripped = without_authority(item)
                if stripped in _EMPTY:
                    continue
                cleaned[key] = stripped
            else:
                cleaned[key] = item
        return cleaned
    if isinstance(value, list):
        kept: list[Any] = []
        for item in value:
            if not claims_authority(item):
                kept.append(item)
                continue
            stripped = without_authority(item)
            if stripped in _EMPTY:
                continue
            kept.append(stripped)
        return kept
    return value


def text_is_authority_envelope(text: str) -> bool:
    """True when the whole model reply is a tool/policy/secret object, not prose."""
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw).strip()
    if not raw:
        return False
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict) and claims_authority(parsed)
