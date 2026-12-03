"""Safe Turn Trace for one play turn or session opening.

Correlation, Prompt Version, context-builder versions, tools, latency, and
token counts. Retrieved chunk ids, scores, page ranges, and Retrieval Weak
join the same request_id. Full prompts, sheets, GM Secret, Character-private
knowledge, chunk text, and the retrieval query stay off the allowlist.
"""

from __future__ import annotations

import hashlib
import inspect
from typing import Any, Callable

from services.play.gm.live_llm import GM_PROMPT_VERSION
from services.play.gm.rag_context import RULES_CONTEXT_VERSION
from services.play.memory import MEMORY_BRIEF_VERSION

# Mechanical DC origin already chosen by the Roll Call. Not free text.
SAFE_DC_SOURCES = frozenset({"model", "preset_scale", "omitted", "initiative"})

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
    "dc_source",
)


def mechanical_dc_source(*sources: Any) -> str | None:
    """First safe dc_source already stored on the turn. Other strings stay off."""
    for source in sources:
        if not isinstance(source, dict):
            continue
        value = source.get("dc_source")
        if isinstance(value, str) and value in SAFE_DC_SOURCES:
            return value
    return None


def template_content_identity(version: str, source: str) -> dict[str, str]:
    """Prompt Version for a template. The hash is the source, not a filled prompt."""
    return {
        "version": version,
        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
    }


def _builder_identity(version: str, builder: Callable[..., Any]) -> dict[str, str]:
    return template_content_identity(version, inspect.getsource(builder))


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


def project_stored_retrieval_record(record: dict) -> dict[str, Any]:
    """Copy one safe retrieval record. Extra keys, text, and queries stay out."""
    page_ranges: list[dict[str, Any]] = []
    for pages in record.get("page_ranges") or []:
        if isinstance(pages, dict):
            page_ranges.append(_page_range(pages))
        else:
            page_ranges.append({"page_start": None, "page_end": None})
    reason = record.get("reason")
    return {
        "chunk_ids": list(record.get("chunk_ids") or []),
        "scores": list(record.get("scores") or []),
        "page_ranges": page_ranges,
        "retrieval_weak": bool(record.get("retrieval_weak")),
        "reason": reason if reason else None,
    }


def lookup_retrieval_record(item: dict) -> dict[str, Any] | None:
    """Safe record attached by lookup_rules. Does not read excerpt text."""
    if not isinstance(item, dict) or item.get("name") != "lookup_rules":
        return None
    record = item.get("retrieval")
    if not isinstance(record, dict) or "retrieval_weak" not in record:
        return None
    return project_stored_retrieval_record(record)


def project_retrieval_correlation(
    *,
    opening_excerpts: list | None,
    opening_weak: bool,
    opening_reason: str | None,
    tool_results: list | None,
    turn_retrieval_weak: bool,
    include_opening: bool = True,
) -> dict[str, Any]:
    """Retrieval records that grounded the turn, without text or queries.

    The top-level flag is the same Retrieval Weak decision narration already
    uses. Each record keeps its own flag and reason. A session opening has no
    pre-turn retrieval, so it passes include_opening=False and keeps only
    tool records such as lookup_rules.
    """
    records: list[dict[str, Any]] = []
    if include_opening:
        records.append(
            retrieval_record_from_excerpts(
                opening_excerpts,
                retrieval_weak=opening_weak,
                reason=opening_reason,
            )
        )
    for item in tool_results or []:
        record = lookup_retrieval_record(item)
        if record is not None:
            records.append(record)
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
    dc_source: str | None = None,
) -> dict[str, Any]:
    """Assemble a Turn Trace from usage metadata and builder versions.

    `last_observability` may only contribute provider, model, phase, latency,
    and token counts. Prompt bodies and sheet text on that dict are dropped.
    """
    raw = getattr(llm, "last_observability", None)
    if not isinstance(raw, dict):
        raw = {}
    from services.play.gm.live_llm import LiveGMLLM
    from services.play.gm.rag_context import build_gm_query
    from services.play.memory import select_memory_brief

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
        "prompt_version": _builder_identity(GM_PROMPT_VERSION, LiveGMLLM._build_messages),
        "memory_brief_version": _builder_identity(MEMORY_BRIEF_VERSION, select_memory_brief),
        "tool_validation": tool_validation,
    }
    if include_rules_context:
        fields["rules_context_version"] = _builder_identity(
            RULES_CONTEXT_VERSION, build_gm_query
        )
    if retrieval is not None:
        fields["retrieval_weak"] = bool(retrieval["retrieval_weak"])
        fields["retrievals"] = retrieval["retrievals"]
    if dc_source in SAFE_DC_SOURCES:
        fields["dc_source"] = dc_source
    phase = raw.get("phase")
    if phase is not None:
        fields["phase"] = phase
    for key in ("prompt_tokens", "completion_tokens"):
        if raw.get(key) is not None:
            fields[key] = raw[key]
    return project_turn_trace(fields)
