"""Job completion requires a valid Campaign Blueprint before a Campaign can be seeded."""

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

MISSING_BLUEPRINT = "missing_blueprint"
MISSING_BLUEPRINT_ERROR = "Campaign Blueprint is missing; the Job cannot be completed"
INVALID_BLUEPRINT = "invalid_blueprint"
INVALID_BLUEPRINT_ERROR = "Campaign Blueprint is invalid; the Job cannot be completed"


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


def _historical_completed_without_blueprint(Session, user_id: str) -> Job:
    job = create_job_record(
        job_id="job-historical",
        user_id=user_id,
        complexity="simples",
        language="en",
        filename="old.pdf",
        credits_charged=0,
    )
    db = Session()
    row = db.query(Job).filter(Job.id == job.id).first()
    row.status = "completed"
    row.campaign_s3_key = "campaigns/historical.md"
    row.blueprint_json = None
    db.commit()
    db.refresh(row)
    db.close()
    return row


def _embed_unavailable(texts, batch_size=32):
    raise RuntimeError("embeddings stub")


def _patch_generation_io(monkeypatch, llm) -> None:
    monkeypatch.setattr(
        "tasks.campaign_tasks.download_file_from_s3",
        lambda file_url, job_id: "/tmp/book.pdf",
    )
    monkeypatch.setattr("tasks.campaign_tasks.validate_pdf", lambda file_path: (True, "OK"))
    monkeypatch.setattr("tasks.campaign_tasks.cleanup_temp_files", lambda file_path: None)
    monkeypatch.setattr("tasks.campaign_tasks.is_configured", lambda: True)
    monkeypatch.setattr("tasks.campaign_tasks.complete", llm)
    monkeypatch.setattr("services.rag.embeddings.embed_texts", _embed_unavailable)
    monkeypatch.setattr("services.rag.retrieval.embed_texts", _embed_unavailable)
    monkeypatch.setattr(
        "tasks.campaign_tasks.validate_campaign",
        lambda *args, **kwargs: (True, [], 90),
    )
    monkeypatch.setattr(
        "tasks.campaign_tasks.save_campaign_to_s3",
        lambda content, filename: {
            "file_url": "https://s3/campaigns/partial.md",
            "s3_key": "campaigns/partial.md",
        },
    )
    monkeypatch.setattr(
        "services.rag.indexer.ensure_indexed",
        lambda *args, **kwargs: {
            "book_id": "bk_partial",
            "index_reused": False,
            "chunk_count": 2,
            "skipped": False,
        },
    )
    monkeypatch.setattr(
        "services.rag.context_packer.pack_campaign_context",
        lambda *args, **kwargs: {
            "book_context": "The city of Valdris drowns beneath the Sahuagin Court.",
            "key_terms": ["Valdris", "Sahuagin"],
            "chunks_used": 2,
            "token_count": 120,
            "setting": "Valdris",
        },
    )


def _markdown_only_llm(prompt, model=None):
    return "# Overview\nSession 1\nThe harbor floods."


def _incomplete_plan_llm(prompt, model=None):
    """JSON that normalizes, but is not a structurally complete Blueprint."""
    return json.dumps(
        {
            "title": "Salt on the Throne",
            "premise": "Valdris is drowning and three powers race to own the last dry street.",
            "sessions": [
                {
                    "number": 1,
                    "title": "Harbor",
                    "objectives": ["Hold the gate"],
                    "scenes": [
                        {
                            "name": "Docks",
                            "location": "Valdris Docks",
                            "npcs": ["Mira"],
                            "approaches": ["talk", "sneak"],
                            "failure": "The sluice opens",
                        }
                    ],
                    "choices": [
                        {"decision": "Warn the court?", "if_a": "Open hunt", "if_b": "Quiet alliance"},
                        {"decision": "Open the sluice?", "if_a": "Flood", "if_b": "Hold"},
                    ],
                }
            ],
        }
    )


def test_manuscript_only_generation_fails_and_does_not_rewrite_history(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    historical = _historical_completed_without_blueprint(Session, user.id)
    create_job_record(
        job_id="job-manuscript-only",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )

    _patch_generation_io(monkeypatch, _markdown_only_llm)

    result = process_campaign_generation(
        job_id="job-manuscript-only",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-manuscript-only").first()
    assert stored.status == "failed"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    assert stored.blueprint_json is None
    assert stored.completed_at is None

    status = get_status("job-manuscript-only", conn=mock_redis)
    response = build_api_response("job-manuscript-only", status)
    assert response["status"] == "failed"
    assert response["error_code"] == MISSING_BLUEPRINT
    assert response["error"] == MISSING_BLUEPRINT_ERROR

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-manuscript-only")
    assert exc.value.code == "job_not_ready"
    assert db.query(Campaign).filter(Campaign.job_id == "job-manuscript-only").count() == 0

    untouched = db.query(Job).filter(Job.id == historical.id).first()
    assert untouched.status == "completed"
    assert untouched.blueprint_json is None
    assert untouched.campaign_s3_key == "campaigns/historical.md"
    db.close()

    with pytest.raises(CampaignCreateError) as historical_exc:
        create_campaign_from_job(user.id, historical.id)
    assert historical_exc.value.code == "missing_blueprint"


def test_incomplete_blueprint_does_not_complete_the_job(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-invalid-blueprint",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _incomplete_plan_llm)

    result = process_campaign_generation(
        job_id="job-invalid-blueprint",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-invalid-blueprint").first()
    assert stored.status == "failed"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    assert stored.blueprint_json is None
    assert stored.completed_at is None
    db.close()

    response = build_api_response(
        "job-invalid-blueprint",
        get_status("job-invalid-blueprint", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == INVALID_BLUEPRINT
    assert response["error"] == INVALID_BLUEPRINT_ERROR

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-invalid-blueprint")
    assert exc.value.code == "job_not_ready"


def _usable_job_redis(conn) -> None:
    """Redis fake that accepts both HSET forms the worker uses."""
    store = conn.data

    def hset(key, *args, mapping=None, **kwargs):
        bucket = store.setdefault(key, {})
        payload = mapping if mapping is not None else kwargs.get("mapping")
        if payload is None and len(args) == 1 and isinstance(args[0], dict):
            payload = args[0]
        if payload is not None:
            bucket.update(payload)
            return
        if len(args) >= 2:
            bucket[str(args[0])] = args[1]

    conn.hset = hset
    conn.lrem = lambda *args, **kwargs: 1


def test_worker_does_not_complete_manuscript_only_result(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-worker-manuscript",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _usable_job_redis(mock_redis)
    mock_redis.hset(
        "rpg:job:job-worker-manuscript",
        mapping={
            "user_id": user.id,
            "credits_charged": "0",
            "file_url": "https://s3/book.pdf",
            "filename": "book.pdf",
            "language": "en",
            "complexity": "simples",
            "system_preset": "generic",
            "party_level": "",
            "tone": "",
            "theme": "sunken city",
            "use_character_sheets": "false",
            "sheet_s3_keys": "[]",
        },
    )
    monkeypatch.setattr(
        "worker.process_campaign_generation",
        lambda **kwargs: {
            "campaign_url": "https://s3/campaigns/partial.md",
            "s3_key": "campaigns/partial.md",
            "preview": "# Overview",
            "file_size": 10,
            "blueprint_seed": None,
            "book_id": "bk_partial",
        },
    )
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)
    monkeypatch.setattr("worker.delete_s3_object", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-worker-manuscript")

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-worker-manuscript").first()
    assert stored.status == "failed"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    assert stored.blueprint_json is None
    assert stored.completed_at is None
    db.close()

    response = build_api_response(
        "job-worker-manuscript",
        get_status("job-worker-manuscript", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == MISSING_BLUEPRINT
    assert response["error"] == MISSING_BLUEPRINT_ERROR

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-worker-manuscript")
    assert exc.value.code == "job_not_ready"


def _queue_worker_job(conn, job_id: str, user_id: str) -> None:
    _usable_job_redis(conn)
    conn.hset(
        f"rpg:job:{job_id}",
        mapping={
            "user_id": user_id,
            "credits_charged": "0",
            "file_url": "https://s3/book.pdf",
            "filename": "book.pdf",
            "language": "en",
            "complexity": "simples",
            "system_preset": "generic",
            "party_level": "",
            "tone": "",
            "theme": "sunken city",
            "use_character_sheets": "false",
            "sheet_s3_keys": "[]",
        },
    )


def test_worker_preserves_generation_blueprint_failure(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-worker-preserve",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _queue_worker_job(mock_redis, "job-worker-preserve", user.id)

    def already_failed(**kwargs):
        from services.job_status import mark_failed
        from services.jobs_db import update_job_status

        update_job_status(
            kwargs["job_id"],
            "failed",
            campaign_s3_key="campaigns/partial.md",
        )
        mark_failed(
            kwargs["job_id"],
            MISSING_BLUEPRINT_ERROR,
            conn=mock_redis,
            error_code=MISSING_BLUEPRINT,
        )
        return None

    monkeypatch.setattr("worker.process_campaign_generation", already_failed)
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-worker-preserve")

    response = build_api_response(
        "job-worker-preserve",
        get_status("job-worker-preserve", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == MISSING_BLUEPRINT
    assert response["error"] == MISSING_BLUEPRINT_ERROR

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-worker-preserve").first()
    assert stored.status == "failed"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    assert stored.completed_at is None
    db.close()


def _plan_or_manuscript_llm(prompt, model=None):
    if "senior RPG campaign planner" in prompt:
        return json.dumps(_min_plan("simples"))
    return (
        "# Salt on the Throne\n"
        "## Overview\n"
        "Captain Mira, Tide Priest, Sahuagin Envoy, and Dock Rat meet "
        "Faction 0 and Faction 1 at Valdris Docks, Place 1, and Place 2 while Front 0 advances.\n"
        "Valdris drowns.\n"
        "## Session 1\n"
        "Harbor.\n"
    )


def test_valid_blueprint_completes_generation(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-valid-blueprint",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _plan_or_manuscript_llm)

    result = process_campaign_generation(
        job_id="job-valid-blueprint",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is not None
    assert result["blueprint_seed"]["title"] == "Salt on the Throne"

    response = build_api_response(
        "job-valid-blueprint",
        get_status("job-valid-blueprint", conn=mock_redis),
    )
    assert response["status"] == "completed"
    assert response["error_code"] is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-valid-blueprint").first()
    assert json.loads(stored.blueprint_json)["title"] == "Salt on the Throne"
    db.close()


def test_worker_completes_job_with_valid_blueprint(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    create_job_record(
        job_id="job-worker-valid",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _queue_worker_job(mock_redis, "job-worker-valid", user.id)
    monkeypatch.setattr(
        "worker.process_campaign_generation",
        lambda **kwargs: {
            "campaign_url": "https://s3/campaigns/partial.md",
            "s3_key": "campaigns/partial.md",
            "preview": "# Salt on the Throne",
            "file_size": 20,
            "blueprint_seed": _min_plan("simples"),
            "book_id": "bk_partial",
        },
    )
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)
    monkeypatch.setattr("worker.delete_s3_object", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-worker-valid")

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-worker-valid").first()
    assert stored.status == "completed"
    assert json.loads(stored.blueprint_json)["title"] == "Salt on the Throne"
    assert stored.campaign_s3_key == "campaigns/partial.md"
    db.close()

    campaign = create_campaign_from_job(user.id, "job-worker-valid")
    assert campaign.title == "Salt on the Throne"
