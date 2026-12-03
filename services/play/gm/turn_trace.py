"""Safe Turn Trace for one play turn or session opening.

Correlation, Prompt Version, context-builder versions, tools, latency, and
token counts. Retrieved chunk ids, scores, page ranges, and Retrieval Weak
join the same request_id. Full prompts, sheets, GM Secret, Character-private
knowledge, chunk text, and the retrieval query stay off the allowlist.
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
    "retrieval_weak",
    "retrievals",
)


def project_turn_trace(fields: dict[str, Any]) -> dict[str, Any]:
    """Copy only allowlisted Turn Trace fields. Absent keys stay absent."""
    return {key: fields[key] for key in TURN_TRACE_KEYS if key in fields}


def _page_range(excerpt: dict) -> dict[str, Any]:
    """Chunk Provenance when the hit carried pages. Unknown stays null."""
    return {
        "page_start": excerpt.get("page_start") if "page_start" in excerpt else None,
        "page_end": excerpt.get("page_end") if "page_end" in excerpt else None,
    }


def retrieval_record_from_excerpts(
    excerpts: list | None,
    *,
    retrieval_weak: bool,
    reason: str | None,
) -> dict[str, Any]:
    """Safe retrieval record. Excerpt text is not copied."""
    chunk_ids: list[Any] = []
    scores: list[Any] = []
    page_ranges: list[dict[str, Any]] = []
    for excerpt in excerpts or []:
        if not isinstance(excerpt, dict):
            continue
        chunk_ids.append(excerpt.get("chunk_id"))
        scores.append(excerpt.get("score"))
        page_ranges.append(_page_range(excerpt))
    return {
        "chunk_ids": chunk_ids,
        "scores": scores,
        "page_ranges": page_ranges,
        "retrieval_weak": bool(retrieval_weak),
        "reason": reason if reason else None,
    }


def project_retrieval_correlation(
    *,
    opening_excerpts: list | None,
    opening_weak: bool,
    opening_reason: str | None,
    tool_results: list | None,
    turn_retrieval_weak: bool,
) -> dict[str, Any]:
    """Retrieval records that grounded the turn, without text or queries.

    The top-level flag is the same Retrieval Weak decision narration already
    uses. Each record keeps its own flag and reason.
    """
    records = [
        retrieval_record_from_excerpts(
            opening_excerpts,
            retrieval_weak=opening_weak,
            reason=opening_reason,
        )
    ]
    for item in tool_results or []:
        if not isinstance(item, dict) or item.get("name") != "lookup_rules":
            continue
        outer = item.get("result") if isinstance(item.get("result"), dict) else {}
        inner = outer.get("result") if isinstance(outer.get("result"), dict) else {}
        if not isinstance(inner, dict) or "retrieval_weak" not in inner:
            continue
        records.append(
            retrieval_record_from_excerpts(
                inner.get("excerpts") or [],
                retrieval_weak=bool(inner.get("retrieval_weak")),
                reason=inner.get("reason"),
            )
        )
    return {
        "retrieval_weak": bool(turn_retrieval_weak),
        "retrievals": records,
    }


def build_turn_trace(
    *,
    request_id: str,
    purpose: str,
    llm: Any,
    brief_meta: dict[str, Any],
    tool_validation: dict[str, Any],
    include_rules_context: bool,
    retrieval: dict[str, Any] | None = None,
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
    if retrieval is not None:
        fields["retrieval_weak"] = bool(retrieval["retrieval_weak"])
        fields["retrievals"] = retrieval["retrievals"]
    phase = raw.get("phase")
    if phase is not None:
        fields["phase"] = phase
    for key in ("prompt_tokens", "completion_tokens"):
        if raw.get(key) is not None:
            fields[key] = raw[key]
    return project_turn_trace(fields)
