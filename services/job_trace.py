"""Safe structural trace for Job generation. Manuscripts, Blueprints, and sheets stay out."""

from __future__ import annotations

import hashlib
import inspect
from typing import Any, Callable

GENERATION_TEMPLATE_VERSION = "1"

_TEMPLATE_ORDER = (
    "plan",
    "overview",
    "session",
    "support",
    "revise",
    "fallback_full",
    "expand_retry",
)

# Phase 3 hard-gate codes. Outcomes are observed from evaluate_layered and the
# completion code the Job already chose. This module does not decide gates.
HARD_GATE_CODES = (
    "invalid_blueprint",
    "blueprint_contradiction",
    "cross_system_concept",
)

_TRACE_FIELDS = (
    "prompt_versions",
    "templates_used",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
)


def _template_functions() -> dict[str, Callable[..., str]]:
    from services.prompt_templates import (
        build_campaign_prompt,
        build_expand_retry_prompt,
        build_overview_prompt,
        build_plan_prompt,
        build_revise_prompt,
        build_session_prompt,
        build_support_prompt,
    )

    return {
        "plan": build_plan_prompt,
        "overview": build_overview_prompt,
        "session": build_session_prompt,
        "support": build_support_prompt,
        "revise": build_revise_prompt,
        "fallback_full": build_campaign_prompt,
        "expand_retry": build_expand_retry_prompt,
    }


def fold_call_usage(
    obs: dict[str, Any] | None,
    *,
    elapsed_ms: float,
    latency_ms: float,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> tuple[float, int | None, int | None]:
    """Add one call's latency and tokens. Unreported tokens stay unset."""
    latency = float(elapsed_ms)
    if isinstance(obs, dict):
        if obs.get("latency_ms") is not None:
            latency = float(obs["latency_ms"])
        if obs.get("prompt_tokens") is not None:
            prompt_tokens = int(prompt_tokens or 0) + int(obs["prompt_tokens"])
        if obs.get("completion_tokens") is not None:
            completion_tokens = int(completion_tokens or 0) + int(obs["completion_tokens"])
    return float(latency_ms) + latency, prompt_tokens, completion_tokens


def note_template_call(
    trace: dict[str, Any] | None,
    template: str,
    obs: dict[str, Any] | None,
    elapsed_ms: float,
) -> dict[str, Any]:
    """Record one later LLM call on an existing trace, still without bodies."""
    safe = dict(trace or {})
    used = list(safe.get("templates_used") or [])
    if template not in used:
        used.append(template)
    safe["templates_used"] = used
    latency_ms, prompt_tokens, completion_tokens = fold_call_usage(
        obs,
        elapsed_ms=elapsed_ms,
        latency_ms=float(safe.get("latency_ms") or 0),
        prompt_tokens=safe.get("prompt_tokens"),
        completion_tokens=safe.get("completion_tokens"),
    )
    safe["latency_ms"] = latency_ms
    safe["prompt_tokens"] = prompt_tokens
    safe["completion_tokens"] = completion_tokens
    return safe


def observe_hard_gates(
    trace: dict[str, Any] | None,
    layered_eval: dict[str, Any] | None,
    completion_code: str | None,
) -> dict[str, Any]:
    """Copy the safe trace and record hard-gate codes without their messages."""
    safe: dict[str, Any] = {}
    if isinstance(trace, dict):
        for key in _TRACE_FIELDS:
            if key in trace:
                safe[key] = trace[key]
    fired: set[str] = set()
    for gate in (layered_eval or {}).get("hard_gates") or []:
        if isinstance(gate, dict) and gate.get("code") in HARD_GATE_CODES:
            fired.add(gate["code"])
    if completion_code in HARD_GATE_CODES:
        fired.add(completion_code)
    safe["hard_gates"] = [
        {"code": code, "outcome": "fail" if code in fired else "pass"}
        for code in HARD_GATE_CODES
    ]
    return safe


def prompt_version_catalog() -> dict[str, dict[str, str]]:
    """Version and content hash of each generation template. Not the filled prompt."""
    functions = _template_functions()
    catalog: dict[str, dict[str, str]] = {}
    for name in _TEMPLATE_ORDER:
        source = inspect.getsource(functions[name])
        catalog[name] = {
            "version": GENERATION_TEMPLATE_VERSION,
            "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        }
    return catalog


class GenerationObservation:
    """Templates invoked while a manuscript was produced, without their bodies."""

    def __init__(self) -> None:
        self.templates_used: list[str] = []
        self._latency_ms = 0.0
        self._prompt_tokens: int | None = None
        self._completion_tokens: int | None = None

    def note_template(self, name: str) -> None:
        if name not in self.templates_used:
            self.templates_used.append(name)

    def note_call(self, llm_fn: Any, elapsed_ms: float) -> None:
        """Add one LLM call. Tokens count only when that call reported them."""
        obs = getattr(llm_fn, "last_observability", None)
        self._latency_ms, self._prompt_tokens, self._completion_tokens = fold_call_usage(
            obs if isinstance(obs, dict) else None,
            elapsed_ms=elapsed_ms,
            latency_ms=self._latency_ms,
            prompt_tokens=self._prompt_tokens,
            completion_tokens=self._completion_tokens,
        )
        if isinstance(obs, dict):
            try:
                llm_fn.last_observability = None
            except Exception:
                pass

    def as_trace(self) -> dict[str, Any]:
        return {
            "prompt_versions": prompt_version_catalog(),
            "templates_used": list(self.templates_used),
            "latency_ms": self._latency_ms,
            "prompt_tokens": self._prompt_tokens,
            "completion_tokens": self._completion_tokens,
        }
