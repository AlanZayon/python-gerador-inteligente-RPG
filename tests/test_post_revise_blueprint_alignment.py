"""After revise or quality, a Job cannot complete when the manuscript contradicts the Blueprint."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from models.entities import Campaign, Job, User
from services.job_status import build_api_response, get_status
from services.jobs_db import create_job_record
from services.play.campaigns import CampaignCreateError, create_campaign_from_job
from tasks.campaign_tasks import process_campaign_generation
from tests.test_campaign_schema import _min_plan
from tests.test_job_blueprint_completion import _patch_generation_io, _queue_worker_job

from services.job_completion import manuscript_alignment_issues

BLUEPRINT_CONTRADICTION = "blueprint_contradiction"
BLUEPRINT_CONTRADICTION_ERROR = (
    "Campaign Blueprint contradicts the final manuscript; the Job cannot be completed"
)


def test_planned_name_only_inside_an_obvious_negation_is_still_missing():
    issues = manuscript_alignment_issues(
        {
            "npcs": [{"name": "Captain Mira"}],
            "sessions": [{"number": 1, "title": "Harbor Watch"}],
        },
        "This is not Captain Mira. The dock is not Harbor Watch.",
    )
    assert issues == [
        "Planned entity missing from manuscript: Captain Mira",
        "Manuscript session missing from manuscript: Harbor Watch",
    ]


def test_planned_name_outside_a_negation_still_counts_as_present():
    issues = manuscript_alignment_issues(
        {"npcs": [{"name": "Captain Mira"}]},
        "Not only Captain Mira holds the gate. She is not the priest.",
    )
    assert issues == []


@pytest.fixture
def db_setup(monkeypatch, mock_redis):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr("services.jobs_db.SessionLocal", Session)
    monkeypatch.setattr("services.play.campaigns.SessionLocal", Session)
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


def _planned_names(plan: dict) -> list[str]:
    names: list[str] = []
    for key in ("npcs", "factions", "locations", "fronts"):
        for item in plan[key]:
            names.append(item["name"])
    return names


def _support_with_cast(names: list[str]) -> str:
    cast = ", ".join(names)
    return (
        f"## Important NPCs\n{cast}\n"
        "## Enemies and Creatures\nNote.\n"
        "## Campaign Challenges and Puzzles\nNote.\n"
        "## Possible Endings\nNote.\n"
        "## Maps and Locations\nNote.\n"
        "## Rewards\nNote.\n"
    )


def test_revise_that_drops_blueprint_entities_does_not_complete_the_job(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    plan = _min_plan("simples")
    names = _planned_names(plan)
    saved: dict[str, str] = {}

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "Revise ONLY" in prompt:
            return (
                "## Important NPCs\n"
                "Lady Voss rules the dry quarter alone.\n"
            )
        if "opening of a play-ready" in prompt:
            return (
                "# Salt on the Throne\n"
                "## Overview\nA bell rings over the harbor.\n"
                "## Starting Hook\nThe tide is already in the street.\n"
            )
        if "ONE playable session" in prompt:
            return "## Session 1\nHarbor.\n"
        if "reference appendix" in prompt:
            return _support_with_cast(names)
        return "# Salt on the Throne\n## Overview\nHarbor.\n"

    def save(content, filename):
        saved["content"] = content
        return {
            "file_url": "https://s3/campaigns/partial.md",
            "s3_key": "campaigns/partial.md",
        }

    create_job_record(
        job_id="job-revise-contradiction",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr("tasks.campaign_tasks.save_campaign_to_s3", save)

    result = process_campaign_generation(
        job_id="job-revise-contradiction",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert "Lady Voss" in saved["content"]
    assert "Captain Mira" not in saved["content"]
    assert result is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-revise-contradiction").first()
    assert stored.status == "failed"
    assert stored.blueprint_json is None
    assert stored.completed_at is None
    assert stored.campaign_s3_key == "campaigns/partial.md"

    response = build_api_response(
        "job-revise-contradiction",
        get_status("job-revise-contradiction", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == BLUEPRINT_CONTRADICTION
    assert response["error"] == BLUEPRINT_CONTRADICTION_ERROR

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-revise-contradiction")
    assert exc.value.code == "job_not_ready"
    assert db.query(Campaign).count() == 0
    db.close()


def _decoy_section() -> str:
    return (
        "## Important NPCs\n"
        "Captain Tide Sahuagin Dock Faction Place Front stand in the harbor. "
        "stake conflict premise theme escalation consequence clock front. "
        "If the players talk, they live. If they fail, the sluice opens. "
        "Alternatively they may sneak. stealth social negotiate investigate. "
        "Want goal secret role motive. DC 12 check skill resource. "
        "objective gm note treasure reward clue.\n"
        + ("detail " * 400)
    )


def test_follow_up_revise_restores_blueprint_entities_and_completes(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    plan = _min_plan("simples")
    names = _planned_names(plan)
    revise_prompts: list[str] = []
    saved: dict[str, str] = {}

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "Revise ONLY" in prompt:
            revise_prompts.append(prompt)
            if len(revise_prompts) == 1:
                return _decoy_section()
            return "## Important NPCs\n" + ", ".join(names) + "\nWant: the harbor holds.\n"
        if "opening of a play-ready" in prompt:
            return (
                "# Salt on the Throne\n## Overview\nA bell rings.\n"
                "## Starting Hook\nThe tide is in the street.\n"
            )
        if "ONE playable session" in prompt:
            return (
                "## Session 1\n"
                "If the players talk, stealth. If they fail, consequence. stake conflict.\n"
            )
        if "reference appendix" in prompt:
            return _support_with_cast(names)
        return "# Salt on the Throne\n## Overview\nHarbor.\n"

    create_job_record(
        job_id="job-revise-restored",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    def save(content, filename):
        saved["content"] = content
        return {
            "file_url": "https://s3/campaigns/restored.md",
            "s3_key": "campaigns/restored.md",
        }

    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr("tasks.campaign_tasks.save_campaign_to_s3", save)

    result = process_campaign_generation(
        job_id="job-revise-restored",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert len(revise_prompts) == 2
    assert "Planned entity missing from manuscript: Captain Mira" not in revise_prompts[0]
    assert "Planned entity missing from manuscript: Captain Mira" in revise_prompts[1]
    assert result is not None
    assert "Captain Mira" in saved["content"]
    assert "Tide Priest" in saved["content"]
    assert [npc["name"] for npc in result["blueprint_seed"]["npcs"]] == [
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
    ]
    assert "Lady Voss" not in json.dumps(result["blueprint_seed"])

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-revise-restored").first()
    saved_blueprint = json.loads(stored.blueprint_json)
    assert [npc["name"] for npc in saved_blueprint["npcs"]] == [
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
    ]
    db.close()

    response = build_api_response(
        "job-revise-restored",
        get_status("job-revise-restored", conn=mock_redis),
    )
    assert response["status"] == "completed"
    assert response["error_code"] is None


def _aligned_manuscript(names: list[str]) -> str:
    cast = ", ".join(names)
    return (
        "# Salt on the Throne\n"
        f"## Overview\n{cast}\n"
        "stake conflict premise theme escalation.\n"
        "## Starting Hook\nThe tide is in the street.\n"
        "## Session 1\n"
        "If the players talk, stealth. If they fail, the sluice opens.\n"
        f"## Important NPCs\n{cast}\n"
        "Want goal secret role.\n"
    )


def _quality_gate(content, complexity, character_names=None, key_terms=None):
    if "EXPANDED HARBOR SCENE" in content or "QUALITY PASS" in content:
        return True, [], 92
    return False, ["Word count 40 below minimum 800"], 25


def _run_job(monkeypatch, llm, job_id: str, user_id: str, save=None):
    create_job_record(
        job_id=job_id,
        user_id=user_id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr("tasks.campaign_tasks.validate_campaign", _quality_gate)
    if save is not None:
        monkeypatch.setattr("tasks.campaign_tasks.save_campaign_to_s3", save)
    return process_campaign_generation(
        job_id=job_id,
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )


def test_discarded_contradictory_quality_retry_does_not_charge_the_aligned_manuscript(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    plan = _min_plan("simples")
    names = _planned_names(plan)
    saved: dict[str, str] = {}

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "Rewrite the COMPLETE" in prompt:
            return (
                "# Salt on the Throne\n"
                "## Overview\nLady Voss rules the dry quarter.\n"
                "## Session 1\nHarbor.\n"
                "QUALITY PASS\n"
            )
        if "Revise ONLY" in prompt:
            return "## Important NPCs\n" + ", ".join(names) + "\n"
        return _aligned_manuscript(names)

    def save(content, filename):
        saved["content"] = content
        return {"file_url": "https://s3/campaigns/bad.md", "s3_key": "campaigns/bad.md"}

    result = _run_job(monkeypatch, llm, "job-expand-contradiction", user.id, save)

    assert result is None
    assert "Lady Voss" not in saved.get("content", "")

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-expand-contradiction").first()
    assert stored.status == "failed"
    assert stored.blueprint_json is None
    assert stored.completed_at is None
    db.close()

    response = build_api_response(
        "job-expand-contradiction",
        get_status("job-expand-contradiction", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] != BLUEPRINT_CONTRADICTION
    assert "quality below threshold" in (response["error"] or "")

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-expand-contradiction")
    assert exc.value.code == "job_not_ready"


def test_aligned_quality_expand_improves_thin_manuscript_and_keeps_blueprint(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    plan = _min_plan("simples")
    names = _planned_names(plan)
    saved: dict[str, str] = {}

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "Rewrite the COMPLETE" in prompt:
            return _aligned_manuscript(names) + "\nEXPANDED HARBOR SCENE\nThe quay holds through the night.\n"
        if "Revise ONLY" in prompt:
            return "## Important NPCs\n" + ", ".join(names) + "\n"
        return _aligned_manuscript(names)

    def save(content, filename):
        saved["content"] = content
        return {"file_url": "https://s3/campaigns/expanded.md", "s3_key": "campaigns/expanded.md"}

    result = _run_job(monkeypatch, llm, "job-expand-aligned", user.id, save)

    assert result is not None
    assert "EXPANDED HARBOR SCENE" in saved["content"]
    assert "Captain Mira" in saved["content"]
    assert "Valdris Docks" in saved["content"]
    assert "Front 0" in saved["content"]
    assert "The priest opened the first sluice" not in saved["content"]
    assert [npc["name"] for npc in result["blueprint_seed"]["npcs"]] == [
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
    ]

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-expand-aligned").first()
    saved_blueprint = json.loads(stored.blueprint_json)
    assert saved_blueprint["secrets_gm"] == ["The priest opened the first sluice"]
    assert [npc["name"] for npc in saved_blueprint["npcs"]] == [
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
    ]
    db.close()

    response = build_api_response(
        "job-expand-aligned",
        get_status("job-expand-aligned", conn=mock_redis),
    )
    assert response["status"] == "completed"
    assert response["error_code"] is None


def test_quality_retry_restores_alignment_after_a_contradictory_expand(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    plan = _min_plan("simples")
    names = _planned_names(plan)
    expand_prompts: list[str] = []
    saved: dict[str, str] = {}

    def llm(prompt, model=None):
        if "senior RPG campaign planner" in prompt:
            return json.dumps(plan)
        if "Rewrite the COMPLETE" in prompt:
            expand_prompts.append(prompt)
            if len(expand_prompts) == 1:
                return (
                    "# Salt on the Throne\n"
                    "## Overview\nLady Voss rules the dry quarter.\n"
                    "## Session 1\nHarbor.\n"
                    "QUALITY PASS\n"
                )
            return (
                _aligned_manuscript(names)
                + "\nEXPANDED HARBOR SCENE\nThe quay holds through the night.\n"
            )
        if "Revise ONLY" in prompt:
            return "## Important NPCs\n" + ", ".join(names) + "\n"
        return _aligned_manuscript(names)

    def save(content, filename):
        saved["content"] = content
        return {"file_url": "https://s3/campaigns/retried.md", "s3_key": "campaigns/retried.md"}

    result = _run_job(monkeypatch, llm, "job-expand-retried", user.id, save)

    assert len(expand_prompts) == 2
    assert "Planned entity missing from manuscript: Captain Mira" not in expand_prompts[0]
    assert "Planned entity missing from manuscript: Captain Mira" in expand_prompts[1]
    assert result is not None
    assert "EXPANDED HARBOR SCENE" in saved["content"]
    assert "Captain Mira" in saved["content"]
    assert "Lady Voss" not in saved["content"]
    assert [npc["name"] for npc in result["blueprint_seed"]["npcs"]] == [
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
    ]

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-expand-retried").first()
    assert json.loads(stored.blueprint_json)["title"] == "Salt on the Throne"
    db.close()


def test_worker_preserves_blueprint_contradiction(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-worker-contradiction",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _queue_worker_job(mock_redis, "job-worker-contradiction", user.id)

    def already_failed(**kwargs):
        from services.job_status import mark_failed
        from services.jobs_db import update_job_status

        update_job_status(kwargs["job_id"], "failed", campaign_s3_key="campaigns/partial.md")
        mark_failed(
            kwargs["job_id"],
            BLUEPRINT_CONTRADICTION_ERROR,
            conn=mock_redis,
            error_code=BLUEPRINT_CONTRADICTION,
        )
        return None

    monkeypatch.setattr("worker.process_campaign_generation", already_failed)
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-worker-contradiction")

    response = build_api_response(
        "job-worker-contradiction",
        get_status("job-worker-contradiction", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == BLUEPRINT_CONTRADICTION
    assert response["error"] == BLUEPRINT_CONTRADICTION_ERROR

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-worker-contradiction").first()
    assert stored.status == "failed"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    assert stored.blueprint_json is None
    assert stored.completed_at is None
    db.close()
