"""Plan parse/domain-validation seam.

Local schema checks are the authority: a JSON object can parse and still
be domain-invalid. LLM calls in these tests are stubs.
"""

import json

from services.campaign_pipeline import generate_campaign_markdown
from services.campaign_schema import parse_json_object, validate_plan_domain
from services.job_completion import INVALID_BLUEPRINT, blueprint_failure
from tests.test_campaign_schema import _min_plan


def test_parseable_json_with_wrong_types_is_not_domain_valid():
    raw = (
        '{"title": "Salt on the Throne", '
        '"premise": "Valdris is drowning and three powers race to own the last dry street.", '
        '"sessions": "not-a-list"}'
    )
    parsed = parse_json_object(raw)
    assert parsed is not None
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("sessions" in issue and "list" in issue for issue in issues)


def test_required_fields_must_be_present_with_the_right_types():
    parsed = parse_json_object(
        '{"title": 12, "premise": "Valdris is drowning and three powers race to own the last dry street.", '
        '"sessions": []}'
    )
    assert parsed is not None
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("title" in issue and "string" in issue for issue in issues)

    missing = parse_json_object(
        '{"title": "Salt on the Throne", "sessions": [], "npcs": [], "factions": [], '
        '"locations": [], "fronts": [], "endings": []}'
    )
    assert missing is not None
    ok, issues = validate_plan_domain(missing)
    assert ok is False
    assert any("premise" in issue and "required" in issue for issue in issues)


def test_dramatic_function_must_be_a_known_enum():
    parsed = {
        "title": "Salt on the Throne",
        "premise": "Valdris is drowning and three powers race to own the last dry street.",
        "sessions": [
            {"number": 1, "title": "Harbor Watch", "dramatic_function": "montage"}
        ],
    }
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("dramatic_function" in issue and "montage" in issue for issue in issues)


def _named(name: str) -> dict:
    return {"name": name}


def test_scene_references_must_name_known_npcs_and_locations():
    parsed = {
        "title": "Salt on the Throne",
        "premise": "Valdris is drowning and three powers race to own the last dry street.",
        "npcs": [_named("Captain Mira")],
        "locations": [_named("Valdris Docks")],
        "factions": [_named("Harbor guild")],
        "fronts": [_named("Flood")],
        "endings": [{"condition": "The gate holds", "outcome": "The quarter survives"}],
        "sessions": [
            {
                "number": 1,
                "title": "Harbor Watch",
                "dramatic_function": "hook",
                "scenes": [
                    {
                        "name": "Sluice",
                        "location": "Sunken Cathedral",
                        "npcs": ["Ghost Envoy"],
                    }
                ],
            }
        ],
    }
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("Sunken Cathedral" in issue and "location" in issue for issue in issues)
    assert any("Ghost Envoy" in issue and "NPC" in issue for issue in issues)


def test_string_npc_is_rejected_even_though_json_parses():
    raw = (
        '{"title": "Salt on the Throne", '
        '"premise": "Valdris is drowning and three powers race to own the last dry street.", '
        '"npcs": ["Captain Mira"], "sessions": []}'
    )
    parsed = parse_json_object(raw)
    assert parsed is not None
    assert parsed["npcs"] == ["Captain Mira"]
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("npcs[0]" in issue and "object" in issue for issue in issues)


def test_session_number_must_be_an_integer():
    parsed = _min_plan("simples")
    parsed["sessions"][0]["number"] = "1"
    ok, issues = validate_plan_domain(parsed)
    assert ok is False
    assert any("number" in issue and "integer" in issue for issue in issues)


def test_complete_plan_with_resolvable_references_is_domain_valid():
    ok, issues = validate_plan_domain(_min_plan("simples"))
    assert ok, issues


def _generation_kwargs(llm):
    return dict(
        book_context="The city of Valdris drowns beneath the Sahuagin Court.",
        key_terms=["Valdris", "Sahuagin"],
        target_language="en",
        complexity="simples",
        guidelines="short",
        system_preset="generic",
        llm_fn=llm,
        fallback_full_prompt="FALLBACK MANUSCRIPT",
    )


def test_parseable_invalid_plan_is_rejected_and_retry_feedback_is_limited():
    bad = _min_plan("simples")
    bad["sessions"][0]["dramatic_function"] = "montage"
    calls = []

    def llm(prompt: str) -> str:
        calls.append(prompt)
        if prompt == "FALLBACK MANUSCRIPT":
            return "# Overview\nValdris still stands."
        return json.dumps(bad)

    markdown, meta = generate_campaign_markdown(**_generation_kwargs(llm))
    planner_calls = [prompt for prompt in calls if "senior RPG campaign planner" in prompt]
    assert meta["plan_used"] is False
    assert meta["pipeline"] == "fallback-full"
    assert "Valdris still stands" in markdown
    retained = meta.get("blueprint_seed")
    if retained is not None:
        retained_ok, _retained_issues = validate_plan_domain(retained)
        assert retained_ok is False
    assert 1 < len(planner_calls) <= 4
    assert any(
        "failed plan validation" in prompt and "montage" in prompt and "dramatic_function" in prompt
        for prompt in planner_calls
    )


def _writer_stub(prompt: str, plan_json: str) -> str | None:
    if "failed plan validation" in prompt:
        return None
    if "senior RPG campaign planner" in prompt:
        return plan_json
    if "opening of a play-ready" in prompt or "exactly these headings" in prompt:
        return "# Salt on the Throne\n## Overview\nValdris drowns."
    if "ONE playable session" in prompt or "THIS SESSION BRIEF" in prompt:
        return "## Session 1: Harbor Watch\nIf the players talk, Mira helps."
    if "reference appendix" in prompt or "Important NPCs" in prompt or "write the reference" in prompt.lower():
        return "## Important NPCs\n### Captain Mira\nWant: crews live."
    return None


def test_corrected_plan_is_accepted_after_validation_feedback():
    bad = _min_plan("simples")
    bad["sessions"][0]["dramatic_function"] = "montage"
    good = _min_plan("simples")

    def llm(prompt: str) -> str:
        if "failed plan validation" in prompt and "montage" in prompt:
            return json.dumps(good)
        written = _writer_stub(prompt, json.dumps(bad))
        if written is not None:
            return written
        return "# Salt\n## Overview\nValdris"

    _markdown, meta = generate_campaign_markdown(**_generation_kwargs(llm))
    assert meta["plan_used"] is True
    assert meta["blueprint_seed"]["sessions"][0]["dramatic_function"] == "hook"


def test_structured_output_is_not_required_for_a_valid_plan():
    plan = _min_plan("simples")

    def llm(prompt: str, **kwargs):
        if kwargs:
            raise AssertionError(f"response_format sent without gateway support: {kwargs}")
        written = _writer_stub(prompt, json.dumps(plan))
        if written is not None:
            return written
        return "# Salt\n## Overview\nValdris"

    _markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(llm),
        response_format_supported=False,
    )
    assert meta["plan_used"] is True


def test_unsupported_response_format_does_not_block_a_valid_plan():
    plan = _min_plan("simples")
    tried = {"format": None}

    def llm(prompt: str, response_format=None):
        if response_format is not None:
            tried["format"] = response_format
            raise RuntimeError("gateway does not support response_format")
        written = _writer_stub(prompt, json.dumps(plan))
        if written is not None:
            return written
        if prompt == "FALLBACK MANUSCRIPT":
            return "# Overview\nValdris still stands."
        return "# Salt\n## Overview\nValdris"

    _markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(llm),
        response_format_supported=True,
    )
    assert tried["format"]["type"] == "json_schema"
    assert meta["plan_used"] is True


def test_incomplete_plan_is_not_written_after_directed_retry():
    incomplete = _min_plan("simples")
    incomplete["sessions"][0]["choices"] = []
    calls: list[str] = []

    def llm(prompt: str) -> str:
        calls.append(prompt)
        if prompt == "FALLBACK MANUSCRIPT":
            return "FALLBACK SHOULD NOT RUN"
        return json.dumps(incomplete)

    markdown, meta = generate_campaign_markdown(**_generation_kwargs(llm))

    planner_calls = [prompt for prompt in calls if "senior RPG campaign planner" in prompt]
    assert any("session choices below minimum" in prompt for prompt in planner_calls)
    assert not any("opening of a play-ready" in prompt for prompt in calls)
    assert not any("ONE playable session" in prompt for prompt in calls)
    assert not any("Revise ONLY" in prompt for prompt in calls)
    assert not any(prompt == "FALLBACK MANUSCRIPT" for prompt in calls)
    assert "FALLBACK SHOULD NOT RUN" not in markdown
    assert meta["plan_used"] is False
    assert meta["pipeline"] == "incomplete-plan"
    assert "session choices below minimum" in meta["plan_issues"]
    failure = blueprint_failure(meta["blueprint_seed"], "simples")
    assert failure is not None
    assert failure[0] == INVALID_BLUEPRINT


def test_directed_retry_that_completes_the_plan_still_writes():
    incomplete = _min_plan("simples")
    incomplete["sessions"][0]["choices"] = []
    complete = _min_plan("simples")

    def llm(prompt: str) -> str:
        if "failed plan validation" in prompt and "session choices below minimum" in prompt:
            return json.dumps(complete)
        written = _writer_stub(prompt, json.dumps(incomplete))
        if written is not None:
            return written
        return json.dumps(incomplete)

    markdown, meta = generate_campaign_markdown(**_generation_kwargs(llm))
    assert meta["plan_used"] is True
    assert meta["blueprint_seed"]["sessions"][0]["choices"]
    assert "Salt on the Throne" in markdown or "Valdris" in markdown


def test_structured_output_cannot_bypass_local_domain_validation():
    bad = _min_plan("simples")
    bad["sessions"][0]["dramatic_function"] = "montage"

    def llm(prompt: str, response_format=None):
        if prompt == "FALLBACK MANUSCRIPT":
            return "# Overview\nValdris still stands."
        return json.dumps(bad)

    markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(llm),
        response_format_supported=True,
    )
    assert meta["plan_used"] is False
    assert meta["pipeline"] == "fallback-full"
    assert "Valdris still stands" in markdown
