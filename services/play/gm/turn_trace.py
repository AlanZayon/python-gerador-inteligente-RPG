"""Safe Turn Trace for one play turn or session opening.

Correlation, Prompt Version, context-builder versions, tools, latency, and
token counts. Full prompts, sheets, GM Secret, and Character-private knowledge
stay off the allowlist.
"""

from __future__ import annotations

from typing import Any

from services.play.gm.live_llm import GM_PROMPT_VERSION
from services.play.gm.rag_context import RULES_CONTEXT_VERSION
from services.play.memory import MEMORY_BRIEF_VERSION

TURN_TRACE_KEYS = (
    "request_id",
    "purpose",
    "phase",
    "provider",
    "model",
    "latency_ms",
    "llm_ms",
    "tts_ms",
    "audio_bytes",
    "prompt_tokens",
    "completion_tokens",
    "brief_version",
    "brief_sha256",
    "brief_chars",
    "brief_token_estimate",
    "prompt_version",
    "memory_brief_version",
    "rules_context_version",
    "tool_validation",
)


def project_turn_trace(fields: dict[str, Any]) -> dict[str, Any]:
    """Copy only allowlisted Turn Trace fields. Absent keys stay absent."""
    return {key: fields[key] for key in TURN_TRACE_KEYS if key in fields}


def build_turn_trace(
    *,
    request_id: str,
    purpose: str,
    llm: Any,
    brief_meta: dict[str, Any],
    tool_validation: dict[str, Any],
    include_rules_context: bool,
) -> dict[str, Any]:
    """Assemble a Turn Trace from usage metadata and builder versions.

    `last_observability` may only contribute provider, model, phase, latency,
    and token counts. Prompt bodies and sheet text on that dict are dropped.
    """
    raw = getattr(llm, "last_observability", None)
    if not isinstance(raw, dict):
        raw = {}
    fields: dict[str, Any] = {
        "request_id": request_id,
        "purpose": purpose,
        "provider": raw.get("provider") or type(llm).__name__,
        "model": raw.get("model"),
        "latency_ms": raw.get("latency_ms"),
        "llm_ms": raw.get("latency_ms"),
        "brief_version": brief_meta.get("brief_version"),
        "brief_sha256": brief_meta.get("brief_sha256"),
        "brief_chars": brief_meta.get("brief_chars"),
        "brief_token_estimate": brief_meta.get("brief_token_estimate"),
        "prompt_version": GM_PROMPT_VERSION,
        "memory_brief_version": MEMORY_BRIEF_VERSION,
        "tool_validation": tool_validation,
    }
    if include_rules_context:
        fields["rules_context_version"] = RULES_CONTEXT_VERSION
    phase = raw.get("phase")
    if phase is not None:
        fields["phase"] = phase
    for key in ("prompt_tokens", "completion_tokens"):
        if raw.get(key) is not None:
            fields[key] = raw[key]
    return project_turn_trace(fields)
