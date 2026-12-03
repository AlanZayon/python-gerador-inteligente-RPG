"""Planner -> writer -> rubric -> selective revision pipeline."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from services.campaign_eval import OVERALL_THRESHOLD, evaluate_rubric, rubric_as_100
from services.job_trace import GenerationObservation
from services.job_completion import manuscript_alignment_issues
from services.campaign_i18n import section_label
from services.campaign_schema import (
    PLAN_JSON_INSTRUCTIONS,
    canonical_complexity,
    state_digest,
    name_registry,
    normalize_plan,
    parse_json_object,
    plan_is_structurally_complete,
    plan_response_format,
    validate_plan_domain,
    session_brief,
)
from services.document_authority import (
    claims_authority,
    text_is_authority_envelope,
    without_authority,
)
from services.prompt_templates import (
    build_overview_prompt,
    build_plan_prompt,
    build_revise_prompt,
    build_session_prompt,
    build_support_prompt,
)

logger = logging.getLogger(__name__)

MAX_PLAN_ATTEMPTS = 2
MAX_REVISION_PASSES = 2
RetrieveFn = Callable[[str], str]
LlmFn = Callable[[str], str]


def _labels(language: str) -> dict[str, str]:
    return {
        "overview": section_label("overview", language),
        "hook": section_label("hook", language),
        "session": section_label("session", language),
        "npcs": section_label("npcs", language),
        "enemies": section_label("enemies", language),
        "puzzles": section_label("puzzles", language),
        "endings": section_label("endings", language),
        "maps": section_label("maps", language),
        "rewards": section_label("rewards", language),
        "objectives": section_label("objectives", language),
    }


def _split_h2(markdown: str) -> list[tuple[str, str]]:
    text = markdown or ""
    parts = re_split_h2(text)
    return parts


def re_split_h2(text: str) -> list[tuple[str, str]]:
    import re

    chunks = re.split(r"(?m)^##\s+", text)
    if not chunks:
        return []
    preamble = chunks[0]
    sections: list[tuple[str, str]] = []
    if preamble.strip() and not preamble.strip().startswith("#"):
        sections.append(("", preamble.strip()))
    elif preamble.strip().startswith("#"):
        sections.append(("#", preamble.strip()))
    for chunk in chunks[1:]:
        heading, _, body = chunk.partition("\n")
        sections.append((heading.strip(), body.strip()))
    return sections


def _campaign_prose(raw: str) -> str | None:
    """Keep campaign prose. A tool/policy/secret object is not a section."""
    if text_is_authority_envelope(raw):
        return None
    return raw


def assemble_markdown(pieces: list[str]) -> str:
    body = "\n\n".join(p.strip() for p in pieces if p and p.strip())
    return body.strip() + "\n"


def _review_plan_text(
    raw: str, complexity: str
) -> tuple[dict[str, Any] | None, list[str], dict[str, Any] | None]:
    """Domain validation is the authority. A parsed object can still be invalid.

    The third value is a normalized plan that failed domain validation, kept
    so Job fail-closed can report an invalid Blueprint instead of a missing one.
    """
    parsed = parse_json_object(raw)
    if isinstance(parsed, dict) and claims_authority(parsed):
        parsed = without_authority(parsed)
    if not isinstance(parsed, dict) or not parsed:
        return None, ["response was not a JSON object"], None
    ok, issues = validate_plan_domain(parsed)
    state = normalize_plan(parsed, complexity)
    if not ok:
        return None, issues, state
    if state is None:
        return None, ["plan could not be normalized into a campaign blueprint"], None
    complete, structural = plan_is_structurally_complete(state, complexity)
    if not complete:
        return state, structural, None
    return state, [], None


def _tracked_llm(
    llm_fn: LlmFn,
    prompt: str,
    observation: GenerationObservation,
    template: str,
    response_format: dict | None = None,
) -> str:
    observation.note_template(template)
    started = time.perf_counter()
    try:
        if response_format is None:
            return llm_fn(prompt)
        return llm_fn(prompt, response_format=response_format)
    finally:
        observation.note_call(llm_fn, (time.perf_counter() - started) * 1000.0)


def _invoke_plan_llm(
    llm_fn: LlmFn,
    prompt: str,
    *,
    response_format_supported: bool,
    observation: GenerationObservation,
) -> str:
    """Try provider structured output only after support is confirmed.

    A rejection or a callable that cannot take response_format falls back
    to the plain prompt. Planning does not depend on that feature.
    """
    if not response_format_supported:
        return _tracked_llm(llm_fn, prompt, observation, "plan")
    try:
        return _tracked_llm(
            llm_fn,
            prompt,
            observation,
            "plan",
            response_format=plan_response_format(),
        )
    except Exception as exc:
        logger.info("Plan response_format skipped: %s", exc)
        return _tracked_llm(llm_fn, prompt, observation, "plan")


def _plan_from_llm(
    llm_fn: LlmFn,
    plan_prompt: str,
    complexity: str,
    *,
    response_format_supported: bool = False,
    observation: GenerationObservation,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return (complete plan to write, or a plan that must not be written)."""

    def call(prompt: str) -> str:
        return _invoke_plan_llm(
            llm_fn,
            prompt,
            response_format_supported=response_format_supported,
            observation=observation,
        )

    state, issues, rejected = _review_plan_text(call(plan_prompt), complexity)
    if state is not None and not issues:
        return state, None
    feedback = "; ".join(issues) if issues else "response was not a JSON object"
    logger.info("Plan failed validation: %s", feedback)
    retry_state, retry_issues, retry_rejected = _review_plan_text(
        call(
            plan_prompt
            + "\n\nYour previous JSON failed plan validation: "
            + feedback
            + "\nReturn corrected JSON only."
        ),
        complexity,
    )
    rejected = retry_rejected or rejected
    if retry_state is not None and not retry_issues:
        return retry_state, None
    if retry_state is not None:
        logger.info("Plan still incomplete: %s", retry_issues)
        return None, retry_state
    if state is not None:
        logger.info("Plan still incomplete after directed retry: %s", issues)
        return None, state
    logger.info("Plan domain invalid: %s", retry_issues)
    return None, rejected


def _retained_plan_is_structurally_incomplete(
    seed: dict[str, Any] | None, complexity: str
) -> bool:
    """A domain-valid Blueprint that still lacks authored narrative structure."""
    if not isinstance(seed, dict):
        return False
    domain_ok, _issues = validate_plan_domain(seed)
    if not domain_ok:
        return False
    complete, _issues = plan_is_structurally_complete(seed, complexity)
    return not complete


def _splice_section(markdown: str, heading: str, new_body: str) -> str:
    import re

    pattern = re.compile(
        rf"(?ms)^##\s+{re.escape(heading)}\s*\n.*?(?=^##\s+|\Z)"
    )
    replacement = new_body.strip() + "\n\n"
    if pattern.search(markdown or ""):
        return pattern.sub(replacement, markdown, count=1)
    return (markdown or "").rstrip() + "\n\n" + replacement


def generate_campaign_markdown(
    *,
    book_context: str,
    key_terms: list[str],
    target_language: str,
    complexity: str,
    guidelines: str,
    system_preset: str | None,
    party_level: str = "",
    tone: str = "",
    theme: str = "",
    character_sheets: str = "",
    llm_fn: LlmFn,
    retrieve_fn: RetrieveFn | None = None,
    fallback_full_prompt: str = "",
    response_format_supported: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Hierarchical generation with fallback to a single full prompt."""
    complexity = canonical_complexity(complexity)
    labels = _labels(target_language)
    meta: dict[str, Any] = {
        "pipeline": "plan-write-revise",
        "plan_used": False,
        "revision_passes": 0,
    }
    observation = GenerationObservation()

    plan_prompt = build_plan_prompt(
        book_context=book_context,
        target_language=target_language,
        complexity=complexity,
        guidelines=guidelines,
        system_preset=system_preset,
        party_level=party_level,
        tone=tone,
        theme=theme,
        character_sheets=character_sheets,
        json_instructions=PLAN_JSON_INSTRUCTIONS,
    )
    state = None
    rejected_seed: dict[str, Any] | None = None
    for _attempt in range(MAX_PLAN_ATTEMPTS):
        accepted, rejected = _plan_from_llm(
            llm_fn,
            plan_prompt,
            complexity,
            response_format_supported=response_format_supported,
            observation=observation,
        )
        if rejected is not None:
            rejected_seed = rejected
        if accepted:
            state = accepted
            break
        if _retained_plan_is_structurally_incomplete(rejected, complexity):
            break

    if state is None and _retained_plan_is_structurally_incomplete(rejected_seed, complexity):
        _complete, structural = plan_is_structurally_complete(rejected_seed, complexity)
        meta["pipeline"] = "incomplete-plan"
        meta["blueprint_seed"] = rejected_seed
        meta["plan_issues"] = structural
        meta["generation_trace"] = observation.as_trace()
        return "", meta

    if state is None:
        meta["pipeline"] = "fallback-full"
        meta["blueprint_seed"] = rejected_seed
        prompt = fallback_full_prompt or plan_prompt
        raw = _tracked_llm(llm_fn, prompt, observation, "fallback_full")
        meta["generation_trace"] = observation.as_trace()
        if text_is_authority_envelope(raw):
            meta["authority_rejected"] = True
            return "", meta
        return raw, meta

    meta["plan_used"] = True
    meta["blueprint_seed"] = state
    meta["title"] = state.get("title")
    digest = state_digest(state)
    if key_terms and not state.get("grounded_terms"):
        state["grounded_terms"] = key_terms[:10]
        digest = state_digest(state)

    overview = _campaign_prose(
        _tracked_llm(
            llm_fn,
            build_overview_prompt(
                digest=digest,
                book_context=book_context,
                target_language=target_language,
                system_preset=system_preset,
                overview_label=labels["overview"],
                hook_label=labels["hook"],
            ),
            observation,
            "overview",
        )
    ) or ""

    previous = []
    session_parts: list[str] = []
    for session in state.get("sessions") or []:
        extra = ""
        if retrieve_fn:
            query = f"{session.get('title')} {' '.join(session.get('objectives') or [])}"
            try:
                extra = retrieve_fn(query) or ""
            except Exception as exc:
                logger.info("Session retrieve skipped: %s", exc)
        session_md = _campaign_prose(
            _tracked_llm(
                llm_fn,
                build_session_prompt(
                    digest=digest,
                    session_json=session_brief(session),
                    previous_summary="\n".join(previous[-3:]),
                    extra_context=extra,
                    target_language=target_language,
                    system_preset=system_preset,
                    session_label=labels["session"],
                    objectives_label=labels["objectives"],
                ),
                observation,
                "session",
            )
        ) or ""
        session_parts.append(session_md)
        previous.append(
            f"S{session.get('number')} {session.get('title')}: "
            + ", ".join(session.get("objectives") or [])
        )

    support = _campaign_prose(
        _tracked_llm(
            llm_fn,
            build_support_prompt(
                digest=digest,
                book_context=book_context,
                target_language=target_language,
                system_preset=system_preset,
                labels=labels,
            ),
            observation,
            "support",
        )
    ) or ""

    markdown = assemble_markdown([overview, *session_parts, support])
    rubric = evaluate_rubric(
        markdown, complexity=complexity, state=state, key_terms=key_terms
    )
    meta["rubric"] = rubric
    meta["quality_score"] = rubric_as_100(rubric)

    passes = 0
    alignment_issues = manuscript_alignment_issues(state, markdown)
    while ((not rubric["passed"]) or alignment_issues) and passes < MAX_REVISION_PASSES:
        passes += 1
        heading = labels["overview"]
        if "npcs" in rubric["weak_categories"]:
            heading = labels["npcs"]
        elif "gameplay" in rubric["weak_categories"] and session_parts:
            heading = f"{labels['session']} 1"
        sections = re_split_h2(markdown)
        body = ""
        match_heading = heading
        for h, b in sections:
            if h and heading.lower() in h.lower():
                match_heading, body = h, b
                break
        revised = _campaign_prose(
            _tracked_llm(
                llm_fn,
                build_revise_prompt(
                    digest=digest,
                    section_heading=match_heading or heading,
                    section_body=body,
                    issues=[*rubric["issues"], *alignment_issues],
                    target_language=target_language,
                    system_preset=system_preset,
                ),
                observation,
                "revise",
            )
        )
        if revised is None:
            continue
        markdown = _splice_section(markdown, match_heading or heading, revised)
        rubric = evaluate_rubric(
            markdown, complexity=complexity, state=state, key_terms=key_terms
        )
        alignment_issues = manuscript_alignment_issues(state, markdown)
        meta["rubric"] = rubric
        meta["quality_score"] = rubric_as_100(rubric)
    meta["revision_passes"] = passes
    meta["names"] = name_registry(state)
    meta["threshold"] = OVERALL_THRESHOLD
    meta["generation_trace"] = observation.as_trace()
    return markdown, meta
