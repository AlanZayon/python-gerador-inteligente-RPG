"""Job generation leaves a safe structural trace."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from models.entities import Job, User
from services.campaign_parse import build_job_meta
from services.campaign_pipeline import generate_campaign_markdown
from services.job_status import build_api_response, get_status
from services.jobs_db import create_job_record
from tasks.campaign_tasks import process_campaign_generation
from tests.test_campaign_schema import _min_plan
from tests.test_job_blueprint_completion import _patch_generation_io

SHEET_TOKEN = "SHEET-PRIVATE-ALDRIC-991"
BLUEPRINT_TOKEN = "BLUEPRINT-PRIVATE-PREMISE-772"
MANUSCRIPT_TOKEN = "MANUSCRIPT-PRIVATE-HARBOR-338"
BOOK_TOKEN = "BOOK-EXCERPT-VALDRIS-TIDAL-COURT-440"

TEMPLATE_IDS = (
    "plan",
    "overview",
    "session",
    "support",
    "revise",
    "fallback_full",
    "expand_retry",
)


def _writing_llm(plan: dict):
    def llm(prompt: str, response_format=None) -> str:
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "opening of a play-ready" in prompt or "exactly these headings" in prompt:
            return (
                "# Salt on the Throne\n## Overview\nValdris drowns.\n"
                "## Starting Hook\nMira slams the sigil down.\n"
                f"{MANUSCRIPT_TOKEN}\n"
            )
        if "ONE playable session" in prompt or "THIS SESSION BRIEF" in prompt:
            return (
                "## Session 1: Harbor Watch\n**Objectives:** Survive.\n"
                f"{MANUSCRIPT_TOKEN}\n"
                "If the players talk, Mira helps. If they fail, the sluice opens."
            )
        if "reference appendix" in prompt:
            return (
                "## Important NPCs\n### Captain Mira\nWant: crews live.\n"
                "## Enemies and Creatures\nSahuagin\n"
                "## Campaign Challenges and Puzzles\nThree clues.\n"
                "## Possible Endings\nTwo endings.\n"
                "## Maps and Locations\nValdris Docks.\n"
                "## Rewards\nHarbor key.\n"
                f"{MANUSCRIPT_TOKEN}\n"
            )
        if "Revise ONLY" in prompt:
            return f"## Overview\nRevised harbor.\n{MANUSCRIPT_TOKEN}\n"
        return f"# Salt\n## Overview\n{MANUSCRIPT_TOKEN}\n"

    return llm


def _generation_kwargs(llm, *, book_context: str, character_sheets: str):
    return dict(
        book_context=book_context,
        key_terms=["Valdris", "Sahuagin"],
        target_language="en",
        complexity="simples",
        guidelines="short",
        system_preset="generic",
        character_sheets=character_sheets,
        llm_fn=llm,
        fallback_full_prompt="FALLBACK " + MANUSCRIPT_TOKEN,
    )


def test_generation_records_prompt_versions_without_manuscript_blueprint_or_sheets():
    plan = _min_plan("simples")
    plan["premise"] = f"Valdris is drowning. {BLUEPRINT_TOKEN}"
    _markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(
            _writing_llm(plan),
            book_context=f"The city of Valdris. {BOOK_TOKEN}",
            character_sheets=f"Name: Aldric.\n{SHEET_TOKEN}",
        )
    )

    trace = meta["generation_trace"]
    versions = trace["prompt_versions"]
    assert set(versions) == set(TEMPLATE_IDS)
    for template_id in TEMPLATE_IDS:
        assert versions[template_id]["version"] == "1"
        assert len(versions[template_id]["sha256"]) == 64
        assert versions[template_id]["sha256"].isalnum()

    assert "plan" in trace["templates_used"]
    assert "overview" in trace["templates_used"]
    assert "session" in trace["templates_used"]
    assert "support" in trace["templates_used"]

    dumped = json.dumps(trace)
    assert SHEET_TOKEN not in dumped
    assert BLUEPRINT_TOKEN not in dumped
    assert MANUSCRIPT_TOKEN not in dumped
    assert BOOK_TOKEN not in dumped
    assert "blueprint_seed" not in trace
    assert "manuscript" not in trace


def test_prompt_version_hash_ignores_book_sheet_and_manuscript_text():
    plan = _min_plan("simples")
    plan["premise"] = BLUEPRINT_TOKEN
    first_md, first = generate_campaign_markdown(
        **_generation_kwargs(
            _writing_llm(plan),
            book_context=BOOK_TOKEN,
            character_sheets=SHEET_TOKEN,
        )
    )
    plan["premise"] = "a different premise with no shared secret"
    _second_md, second = generate_campaign_markdown(
        **_generation_kwargs(
            _writing_llm(plan),
            book_context="An unrelated excerpt about a mountain abbey.",
            character_sheets="Name: Bruna the Miller.",
        )
    )
    assert first_md  # generation still returns prose; the trace is separate
    first_plan = first["generation_trace"]["prompt_versions"]["plan"]["sha256"]
    second_plan = second["generation_trace"]["prompt_versions"]["plan"]["sha256"]
    assert first_plan == second_plan
    assert first_plan != json.dumps(plan)


def test_generation_trace_records_latency_and_tokens_when_the_llm_reports_them():
    plan = _min_plan("simples")
    calls = {"n": 0}
    writer = _writing_llm(plan)

    class ReportingLLM:
        def __call__(self, prompt, response_format=None):
            calls["n"] += 1
            self.last_observability = {
                "latency_ms": 15,
                "prompt_tokens": 4,
                "completion_tokens": 2,
            }
            return writer(prompt, response_format)

    _markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(
            ReportingLLM(),
            book_context=BOOK_TOKEN,
            character_sheets=SHEET_TOKEN,
        )
    )
    trace = meta["generation_trace"]
    assert calls["n"] >= 1
    assert trace["latency_ms"] == 15 * calls["n"]
    assert trace["prompt_tokens"] == 4 * calls["n"]
    assert trace["completion_tokens"] == 2 * calls["n"]
    assert SHEET_TOKEN not in json.dumps(trace)


def test_generation_trace_leaves_tokens_empty_when_the_llm_reports_none():
    plan = _min_plan("simples")
    _markdown, meta = generate_campaign_markdown(
        **_generation_kwargs(
            _writing_llm(plan),
            book_context=BOOK_TOKEN,
            character_sheets=SHEET_TOKEN,
        )
    )
    trace = meta["generation_trace"]
    assert trace["prompt_tokens"] is None
    assert trace["completion_tokens"] is None
    assert trace["latency_ms"] >= 0


HARD_GATE_CODES = (
    "invalid_blueprint",
    "blueprint_contradiction",
    "cross_system_concept",
)

CLIENT_META_KEYS = {
    "title",
    "complexity",
    "language",
    "filename",
    "word_count",
    "session_count",
    "quality_score",
    "book_signals",
    "created_at",
    "completed_at",
}


@pytest.fixture
def db_setup(monkeypatch, mock_redis):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr("services.jobs_db.SessionLocal", Session)
    monkeypatch.setattr("database.SessionLocal", Session)
    monkeypatch.setattr(
        "services.job_status._get_conn",
        lambda decode_responses=True: mock_redis,
    )
    db = Session()
    user = User(clerk_id="host-1", email="host@example.com", plan="free", credits_balance=10)
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user, Session
    db.close()


def _faithful_manuscript() -> str:
    return (
        "# Salt on the Throne\n"
        "## Overview\n"
        "Captain Mira, Tide Priest, Sahuagin Envoy, and Dock Rat meet "
        "Faction 0 and Faction 1 at Valdris Docks, Place 1, and Place 2 while Front 0 advances.\n"
        f"{MANUSCRIPT_TOKEN}\n"
        "## Session 1\nHarbor.\n"
    )


def _job_response(job_id: str, mock_redis):
    return build_api_response(job_id, get_status(job_id, conn=mock_redis))


def test_failed_job_trace_shows_cross_system_code_without_prose(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-trace-cross",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            plan = _min_plan("simples")
            plan["premise"] = f"The watch demands a Wisdom saving throw. {BLUEPRINT_TOKEN}"
            return json.dumps(plan)
        return _faithful_manuscript()

    _patch_generation_io(monkeypatch, llm)
    result = process_campaign_generation(
        job_id="job-trace-cross",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="gurps",
        theme="sunken city",
    )

    assert result is None
    response = _job_response("job-trace-cross", mock_redis)
    assert response["error_code"] == "cross_system_concept"
    trace = response["generation_trace"]
    assert trace["hard_gates"] == [
        {"code": "invalid_blueprint", "outcome": "pass"},
        {"code": "blueprint_contradiction", "outcome": "pass"},
        {"code": "cross_system_concept", "outcome": "fail"},
    ]
    assert [gate["code"] for gate in trace["hard_gates"]] == list(HARD_GATE_CODES)
    dumped = json.dumps(trace)
    assert "saving throw" not in dumped
    assert BLUEPRINT_TOKEN not in dumped
    assert MANUSCRIPT_TOKEN not in dumped
    assert SHEET_TOKEN not in dumped
    assert "message" not in dumped


def test_failed_job_trace_shows_blueprint_contradiction_without_the_entity(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-trace-contradiction",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(_min_plan("simples"))
        return (
            "# Salt on the Throne\n## Overview\nThe harbor is empty.\n"
            f"{MANUSCRIPT_TOKEN}\n## Session 1\nNobody named.\n"
        )

    _patch_generation_io(monkeypatch, llm)
    result = process_campaign_generation(
        job_id="job-trace-contradiction",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None
    response = _job_response("job-trace-contradiction", mock_redis)
    assert response["error_code"] == "blueprint_contradiction"
    outcomes = {gate["code"]: gate["outcome"] for gate in response["generation_trace"]["hard_gates"]}
    assert outcomes == {
        "invalid_blueprint": "pass",
        "blueprint_contradiction": "fail",
        "cross_system_concept": "pass",
    }
    dumped = json.dumps(response["generation_trace"])
    assert "Captain Mira" not in dumped
    assert MANUSCRIPT_TOKEN not in dumped


def test_failed_job_trace_shows_invalid_blueprint_without_the_plan_body(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-trace-invalid",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    def llm(prompt, model=None):
        return json.dumps(
            {
                "title": "Salt on the Throne",
                "premise": f"Valdris is drowning. {BLUEPRINT_TOKEN}",
                "sessions": [
                    {
                        "number": 1,
                        "title": "Harbor",
                        "objectives": ["Hold the gate"],
                    }
                ],
            }
        )

    _patch_generation_io(monkeypatch, llm)
    result = process_campaign_generation(
        job_id="job-trace-invalid",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None
    response = _job_response("job-trace-invalid", mock_redis)
    assert response["error_code"] == "invalid_blueprint"
    outcomes = {gate["code"]: gate["outcome"] for gate in response["generation_trace"]["hard_gates"]}
    assert outcomes["invalid_blueprint"] == "fail"
    dumped = json.dumps(response["generation_trace"])
    assert BLUEPRINT_TOKEN not in dumped
    assert "Salt on the Throne" not in dumped


def test_completed_job_keeps_quality_score_and_passing_gates(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    create_job_record(
        job_id="job-trace-ok",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    calls = {"n": 0}

    def llm(prompt, model=None, response_format=None):
        calls["n"] += 1
        llm.last_observability = {
            "latency_ms": 10,
            "prompt_tokens": 3,
            "completion_tokens": 1,
        }
        if "senior RPG campaign planner" in prompt:
            plan = _min_plan("simples")
            plan["premise"] = f"Valdris is drowning under the court. {BLUEPRINT_TOKEN}"
            return json.dumps(plan)
        return _faithful_manuscript()

    _patch_generation_io(monkeypatch, llm)
    result = process_campaign_generation(
        job_id="job-trace-ok",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is not None
    assert result["quality_score"] == 90
    assert calls["n"] >= 1
    trace = result["generation_trace"]
    assert {gate["code"]: gate["outcome"] for gate in trace["hard_gates"]} == {
        "invalid_blueprint": "pass",
        "blueprint_contradiction": "pass",
        "cross_system_concept": "pass",
    }
    assert trace["prompt_tokens"] == 3 * calls["n"]
    assert trace["completion_tokens"] == 1 * calls["n"]
    assert trace["latency_ms"] == 10 * calls["n"]
    dumped = json.dumps(trace)
    assert BLUEPRINT_TOKEN not in dumped
    assert MANUSCRIPT_TOKEN not in dumped

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-trace-ok").first()
    client_meta = build_job_meta(stored, result["preview"], redis_result=result)
    db.close()
    assert client_meta["quality_score"] == 90
    assert set(client_meta) == CLIENT_META_KEYS
    assert "generation_trace" not in client_meta

    saved = get_status("job-trace-ok", conn=mock_redis)
    assert saved["data"]["quality_score"] == "90"
    api = _job_response("job-trace-ok", mock_redis)
    assert api["status"] == "completed"
    assert api["error_code"] is None
    assert api["generation_trace"]["hard_gates"] == trace["hard_gates"]


def test_quality_retry_records_expand_retry_template_without_the_draft(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-trace-retry",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    state = {"retried": False}

    def validate(*args, **kwargs):
        if not state["retried"]:
            return False, ["Word count 40 below minimum 800"], 20
        return True, [], 90

    def llm(prompt, model=None):
        if "Fix these issues:" in prompt:
            state["retried"] = True
        if "senior RPG campaign planner" in prompt:
            return json.dumps(_min_plan("simples"))
        return _faithful_manuscript()

    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr("tasks.campaign_tasks.validate_campaign", validate)
    result = process_campaign_generation(
        job_id="job-trace-retry",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is not None
    assert result["quality_score"] == 90
    assert "expand_retry" in result["generation_trace"]["templates_used"]
    assert MANUSCRIPT_TOKEN not in json.dumps(result["generation_trace"])


def test_quality_failure_still_leaves_a_trace_without_the_manuscript(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-trace-quality",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    def llm(prompt, model=None, response_format=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(_min_plan("simples"))
        return _faithful_manuscript()

    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr(
        "tasks.campaign_tasks.validate_campaign",
        lambda *args, **kwargs: (False, ["Word count 40 below minimum 800"], 20),
    )
    result = process_campaign_generation(
        job_id="job-trace-quality",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None
    response = _job_response("job-trace-quality", mock_redis)
    assert response["status"] == "failed"
    assert response["error_code"] is None
    trace = response["generation_trace"]
    assert "expand_retry" in trace["templates_used"]
    assert {gate["code"]: gate["outcome"] for gate in trace["hard_gates"]} == {
        "invalid_blueprint": "pass",
        "blueprint_contradiction": "pass",
        "cross_system_concept": "pass",
    }
    assert MANUSCRIPT_TOKEN not in json.dumps(trace)
