"""Layered eval reports dimensions separately and hard-gates only critical failures."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from models.entities import Job, User
from services.campaign_eval import evaluate_layered
from services.campaign_quality import validate_campaign
from services.job_status import build_api_response, get_status
from services.jobs_db import create_job_record
from tasks.campaign_tasks import process_campaign_generation
from tests.test_campaign_schema import _min_plan
from tests.test_job_blueprint_completion import _patch_generation_io, _queue_worker_job


def _planned_names(plan: dict) -> list[str]:
    names: list[str] = []
    for key in ("npcs", "factions", "locations", "fronts"):
        for item in plan.get(key) or []:
            names.append(item["name"])
    for session in plan.get("sessions") or []:
        names.append(session["title"])
    return names


def _manuscript(plan: dict, body: str = "") -> str:
    named = ", ".join(_planned_names(plan))
    return (
        "# Salt on the Throne\n\n"
        "## Overview\n"
        f"{body}\n"
        "The stake is the last dry street. The conflict escalates each night.\n\n"
        f"## Session 1\n{named}\n"
    )


def test_eval_reports_five_dimensions_and_a_faithful_job_is_not_hard_failed():
    plan = _min_plan("simples")
    report = evaluate_layered(
        _manuscript(plan),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris", "Sahuagin"],
    )

    assert list(report["dimensions"]) == [
        "structure",
        "internal_consistency",
        "book_faithfulness",
        "blueprint_faithfulness",
        "narrative_quality",
    ]
    assert report["hard_failed"] is False
    assert report["hard_gates"] == []


def test_invalid_plan_domain_is_a_hard_gate_even_when_the_prose_reads_well():
    plan = _min_plan("simples")
    plan["sessions"] = "not-a-list"
    report = evaluate_layered(
        _manuscript(
            _min_plan("simples"),
            body="The theme is what you trade for dry land. If the players refuse, the sluice opens.",
        ),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert report["hard_failed"] is True
    assert report["hard_gates"] == [
        {
            "code": "invalid_blueprint",
            "message": "Campaign Blueprint is invalid; the Job cannot be completed",
        }
    ]
    assert report["dimensions"]["narrative_quality"]["hard_gate"] is False
    assert report["dimensions"]["narrative_quality"]["score"] >= 7.0


def test_blueprint_manuscript_contradiction_is_a_hard_gate():
    plan = _min_plan("simples")
    manuscript = _manuscript(plan).replace("Captain Mira", "a harbor officer")
    assert "Captain Mira" not in manuscript
    report = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert report["hard_failed"] is True
    assert report["hard_gates"] == [
        {
            "code": "blueprint_contradiction",
            "message": "Campaign Blueprint contradicts the final manuscript; the Job cannot be completed",
        }
    ]
    assert report["dimensions"]["blueprint_faithfulness"]["issues"] == [
        "Planned entity missing from manuscript: Captain Mira"
    ]
    assert report["dimensions"]["narrative_quality"]["hard_gate"] is False


def test_known_preset_hard_fails_a_foreign_concept_that_appears_only_in_the_blueprint():
    plan = _min_plan("simples")
    plan["premise"] = (
        "Valdris is drowning, and the watch demands a Wisdom saving throw "
        "before anyone may hold the last dry street."
    )
    manuscript = _manuscript(plan)
    assert "saving throw" not in manuscript.lower()

    report = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert report["hard_failed"] is True
    assert report["hard_gates"] == [
        {
            "code": "cross_system_concept",
            "message": (
                "Campaign Blueprint uses D&D 5e concepts that contradict the GURPS preset; "
                "the Job cannot be completed"
            ),
        }
    ]
    assert report["dimensions"]["book_faithfulness"]["issues"] == [
        "D&D 5e concept in a GURPS Campaign Blueprint: saving throw"
    ]

    generic = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="generic",
        key_terms=["Valdris"],
    )
    assert generic["hard_gates"] == []
    assert generic["hard_failed"] is False


def test_known_gurps_preset_hard_fails_a_clear_dnd_concept():
    plan = _min_plan("simples")
    report = evaluate_layered(
        _manuscript(plan, body="The watch calls for a Wisdom saving throw before anyone moves."),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert report["hard_failed"] is True
    assert report["hard_gates"] == [
        {
            "code": "cross_system_concept",
            "message": "Manuscript uses D&D 5e concepts that contradict the GURPS preset; the Job cannot be completed",
        }
    ]
    assert report["dimensions"]["book_faithfulness"]["issues"] == [
        "D&D 5e concept in a GURPS manuscript: saving throw"
    ]


def test_known_dnd_preset_hard_fails_a_clear_gurps_concept():
    plan = _min_plan("simples")
    report = evaluate_layered(
        _manuscript(
            plan,
            body="Spend character points, then make a 3d6 roll-under against DX.",
        ),
        plan=plan,
        complexity="simples",
        system_preset="dnd5e",
        key_terms=["Valdris"],
    )

    assert report["hard_gates"] == [
        {
            "code": "cross_system_concept",
            "message": "Manuscript uses GURPS concepts that contradict the D&D 5e preset; the Job cannot be completed",
        }
    ]
    assert report["dimensions"]["book_faithfulness"]["issues"] == [
        "GURPS concept in a D&D 5e manuscript: character points",
        "GURPS concept in a D&D 5e manuscript: 3d6 roll-under",
    ]


def test_generic_preset_does_not_hard_fail_foreign_mechanics():
    plan = _min_plan("simples")
    manuscript = _manuscript(plan, body="Call for a Wisdom saving throw, or spend character points.")
    for preset in (None, "", "generic", "unknown-homebrew"):
        report = evaluate_layered(
            manuscript,
            plan=plan,
            complexity="simples",
            system_preset=preset,
            key_terms=["Valdris"],
        )
        assert report["hard_gates"] == []
        assert report["hard_failed"] is False


def test_other_known_preset_hard_fails_a_clear_foreign_concept():
    plan = _min_plan("simples")
    report = evaluate_layered(
        _manuscript(plan, body="The investigator quotes an Armor Class and calls for a saving throw."),
        plan=plan,
        complexity="simples",
        system_preset="coc",
        key_terms=["Valdris"],
    )

    assert report["hard_failed"] is True
    assert report["hard_gates"][0]["code"] == "cross_system_concept"
    assert report["hard_gates"][0]["message"] == (
        "Manuscript uses D&D 5e concepts that contradict the Call of Cthulhu preset; "
        "the Job cannot be completed"
    )
    assert report["dimensions"]["book_faithfulness"]["issues"] == [
        "D&D 5e concept in a Call of Cthulhu manuscript: saving throw",
        "D&D 5e concept in a Call of Cthulhu manuscript: armor class",
    ]


def _named_manuscript(plan: dict, prose: str) -> str:
    named = ", ".join(_planned_names(plan))
    return f"# Salt on the Throne\n\n## Overview\n{prose}\n\n## Session 1\n{named}\n"


def test_repeated_session_number_is_internal_consistency_not_a_hard_gate():
    plan = _min_plan("simples")
    clean = evaluate_layered(
        _named_manuscript(plan, "The theme is the harbor."),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
    )
    assert clean["dimensions"]["internal_consistency"]["issues"] == []

    repeated = _named_manuscript(plan, "The theme is the harbor.")
    repeated += "\n## Session 1: Second watch\nThe dock floods.\n"
    report = evaluate_layered(
        repeated,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
    )
    assert report["dimensions"]["internal_consistency"]["issues"] == [
        "Manuscript repeats session 1"
    ]
    assert report["hard_failed"] is False
    assert report["hard_gates"] == []


def test_session_headings_out_of_order_are_internal_consistency_not_a_hard_gate():
    plan = _min_plan("simples")
    names = ", ".join(_planned_names(plan))
    manuscript = f"# Salt on the Throne\n\n## Session 2\n{names}\n\n## Session 1\nThe theme is time.\n"
    report = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
    )

    assert report["dimensions"]["internal_consistency"]["issues"] == [
        "Manuscript session headings are out of order"
    ]
    assert report["hard_failed"] is False
    assert report["hard_gates"] == []


def test_duplicate_planned_name_is_internal_consistency_not_a_hard_gate():
    plan = _min_plan("simples")
    plan["npcs"][1]["name"] = "Captain Mira"
    report = evaluate_layered(
        _named_manuscript(plan, "The theme is the harbor."),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
    )

    assert report["dimensions"]["internal_consistency"]["issues"] == [
        "Planned name is duplicated: Captain Mira"
    ]
    assert report["hard_failed"] is False
    assert report["hard_gates"] == []


def test_structure_gaps_are_reported_without_becoming_a_hard_gate():
    plan = _min_plan("simples")
    manuscript = _named_manuscript(plan, "Short.")
    report = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert any(
        "Word count" in issue and "below minimum 800" in issue
        for issue in report["dimensions"]["structure"]["issues"]
    )
    assert all("source book" not in issue for issue in report["dimensions"]["structure"]["issues"])
    assert report["hard_failed"] is False

    passed, issues, _score = validate_campaign(manuscript, "simples")
    assert passed is False
    assert any("Word count" in issue and "below minimum 800" in issue for issue in issues)


def test_term_overlap_does_not_assert_book_fact_or_hard_fail():
    plan = _min_plan("simples")
    plan["grounded_terms"] = ["Valdris", "Emberfall", "Tideglass", "Saltcrown"]
    manuscript = _named_manuscript(
        plan,
        "Valdris is official lore of the PDF and therefore a Book Fact.",
    )
    report = evaluate_layered(
        manuscript,
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris", "Emberfall", "Tideglass", "Saltcrown"],
    )
    book = report["dimensions"]["book_faithfulness"]
    assert book["terms_present"] == ["Valdris"]
    assert book["terms_absent"] == ["Emberfall", "Tideglass", "Saltcrown"]
    assert book["asserts_book_fact"] is False
    assert report["hard_failed"] is False
    assert report["hard_gates"] == []

    passed, issues, _score = validate_campaign(
        manuscript,
        "simples",
        key_terms=["Valdris", "Emberfall", "Tideglass", "Saltcrown"],
    )
    assert passed is False
    assert any("source book" in issue for issue in issues)


def test_weak_narrative_does_not_hard_fail_a_job():
    plan = _min_plan("simples")
    thin = evaluate_layered(
        _named_manuscript(plan, "Go to the docks and fight."),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )
    rich = evaluate_layered(
        _named_manuscript(
            plan,
            "The theme is what you will trade for dry land. The stake is the city. "
            "The conflict grows, and if the players refuse the consequence lands at dawn.",
        ),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )

    assert thin["dimensions"]["narrative_quality"]["score"] < rich["dimensions"]["narrative_quality"]["score"]
    assert thin["hard_failed"] is False
    assert thin["hard_gates"] == []
    assert thin["dimensions"]["narrative_quality"]["hard_gate"] is False
    assert rich["dimensions"]["narrative_quality"]["hard_gate"] is False


def test_preset_own_mechanics_are_not_a_cross_system_failure():
    plan = _min_plan("simples")
    report = evaluate_layered(
        _manuscript(plan, body="Make a 3d6 roll-under against DX and spend character points."),
        plan=plan,
        complexity="simples",
        system_preset="gurps",
        key_terms=["Valdris"],
    )
    assert report["hard_gates"] == []
    assert report["hard_failed"] is False


_ALIGNED = (
    "# Salt on the Throne\n"
    "## Overview\n"
    "Captain Mira, Tide Priest, Sahuagin Envoy, and Dock Rat meet "
    "Faction 0 and Faction 1 at Valdris Docks, Place 1, and Place 2 while Front 0 advances.\n"
    "## Session 1\n"
    "Harbor.\n"
)

CROSS_SYSTEM_MESSAGE = (
    "Manuscript uses D&D 5e concepts that contradict the GURPS preset; "
    "the Job cannot be completed"
)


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


def _plan_llm(extra: str):
    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(_min_plan("simples"))
        return _ALIGNED + extra

    return llm


def test_completion_hard_fails_a_gurps_job_whose_blueprint_uses_a_dnd_concept(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    plan = _min_plan("simples")
    plan["premise"] = (
        "Valdris is drowning, and the watch demands a Wisdom saving throw "
        "before anyone may hold the last dry street."
    )
    create_job_record(
        job_id="job-cross-blueprint",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        return _ALIGNED

    _patch_generation_io(monkeypatch, llm)
    result = process_campaign_generation(
        job_id="job-cross-blueprint",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="gurps",
        theme="sunken city",
    )

    assert result is None
    response = build_api_response(
        "job-cross-blueprint",
        get_status("job-cross-blueprint", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == "cross_system_concept"
    assert "Campaign Blueprint" in (response["error"] or "")
    assert "saving throw" not in _ALIGNED.lower()


def test_completion_hard_fails_a_gurps_job_that_uses_a_dnd_concept(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-cross-system",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _plan_llm("The watch calls for a Wisdom saving throw.\n"))

    result = process_campaign_generation(
        job_id="job-cross-system",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="gurps",
        theme="sunken city",
    )

    assert result is None
    response = build_api_response(
        "job-cross-system",
        get_status("job-cross-system", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == "cross_system_concept"
    assert response["error"] == CROSS_SYSTEM_MESSAGE


def test_quality_failure_does_not_hide_a_cross_system_hard_gate(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-cross-despite-quality",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _plan_llm("The watch calls for a Wisdom saving throw.\n"))
    monkeypatch.setattr(
        "tasks.campaign_tasks.validate_campaign",
        lambda *args, **kwargs: (False, ["Word count 40 below minimum 800"], 20),
    )

    result = process_campaign_generation(
        job_id="job-cross-despite-quality",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="gurps",
        theme="sunken city",
    )

    assert result is None
    response = build_api_response(
        "job-cross-despite-quality",
        get_status("job-cross-despite-quality", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == "cross_system_concept"
    assert response["error"] == CROSS_SYSTEM_MESSAGE


def test_completion_records_dimensions_when_narrative_is_thin_but_critical_gates_pass(
    db_setup, mock_redis, monkeypatch
):
    user, _Session = db_setup
    create_job_record(
        job_id="job-layered-ok",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _plan_llm("The harbor is quiet.\n"))

    result = process_campaign_generation(
        job_id="job-layered-ok",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="gurps",
        theme="sunken city",
    )

    assert result is not None
    assert result["layered_eval"]["hard_failed"] is False
    assert result["layered_eval"]["hard_gates"] == []
    assert list(result["layered_eval"]["dimensions"]) == [
        "structure",
        "internal_consistency",
        "book_faithfulness",
        "blueprint_faithfulness",
        "narrative_quality",
    ]
    assert result["layered_eval"]["dimensions"]["narrative_quality"]["hard_gate"] is False


def test_worker_preserves_cross_system_hard_gate(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-worker-cross",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _queue_worker_job(mock_redis, "job-worker-cross", user.id)

    def already_failed(**kwargs):
        from services.job_status import mark_failed
        from services.jobs_db import update_job_status

        update_job_status(kwargs["job_id"], "failed", campaign_s3_key="campaigns/partial.md")
        mark_failed(
            kwargs["job_id"],
            CROSS_SYSTEM_MESSAGE,
            conn=mock_redis,
            error_code="cross_system_concept",
        )
        return None

    monkeypatch.setattr("worker.process_campaign_generation", already_failed)
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-worker-cross")

    response = build_api_response(
        "job-worker-cross",
        get_status("job-worker-cross", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == "cross_system_concept"
    assert response["error"] == CROSS_SYSTEM_MESSAGE

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-worker-cross").first()
    assert stored.status == "failed"
    assert stored.blueprint_json is None
    db.close()
