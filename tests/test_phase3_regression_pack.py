"""Phase 3 regression pack: Phase 1–2 contracts still hold after faithfulness work.

Seams (approved):
- Job completion stays fail-closed without a valid Campaign Blueprint.
- Play still withholds book rules on Retrieval Weak and keeps Chunk Provenance
  when a lookup is supported.
- An aligned plan→write→revise run still completes with a stubbed llm_fn.

Misses the full Phase 1–2 suites (Brief, registry, combat, indexing). Those
modules stay as-is; this pack does not replace them.

CI runs this file inside `pytest -q` with stubs only (no live LLM). Focused
selection: `python -m pytest tests/test_phase3_regression_pack.py -q`
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, Job, User
from services.job_status import build_api_response, get_status
from services.jobs_db import create_job_record
from services.play.campaigns import CampaignCreateError, create_campaign_from_job
from services.play.gm import submit_player_action
from services.play.gm.mock_llm import LLMTurn, MockGMLLM
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)
from tasks.campaign_tasks import process_campaign_generation
from tests.test_campaign_schema import _min_plan

MISSING_BLUEPRINT = "missing_blueprint"
MISSING_BLUEPRINT_ERROR = "Campaign Blueprint is missing; the Job cannot be completed"

_CAST = (
    "Captain Mira, Tide Priest, Sahuagin Envoy, Dock Rat, "
    "Faction 0, Faction 1, Valdris Docks, Place 1, Place 2, and Front 0"
)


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
    user = User(clerk_id="host-p3", email="host-p3@example.com", plan="free", credits_balance=10)
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user, Session
    db.close()


def _historical_completed_without_blueprint(Session, user_id: str) -> Job:
    job = create_job_record(
        job_id="job-p3-historical",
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
            "book_id": "bk_p3_regression",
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


def _markdown_only_llm(prompt, model=None, response_format=None):
    return "# Overview\nSession 1\nThe harbor floods."


def test_job_without_a_valid_blueprint_fails_closed(db_setup, mock_redis, monkeypatch):
    user, Session = db_setup
    historical = _historical_completed_without_blueprint(Session, user.id)
    create_job_record(
        job_id="job-p3-manuscript-only",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _markdown_only_llm)

    result = process_campaign_generation(
        job_id="job-p3-manuscript-only",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
    )

    assert result is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-p3-manuscript-only").first()
    assert stored.status == "failed"
    assert stored.blueprint_json is None
    assert stored.completed_at is None

    response = build_api_response(
        "job-p3-manuscript-only",
        get_status("job-p3-manuscript-only", conn=mock_redis),
    )
    assert response["status"] == "failed"
    assert response["error_code"] == MISSING_BLUEPRINT
    assert response["error"] == MISSING_BLUEPRINT_ERROR

    with pytest.raises(CampaignCreateError) as exc:
        create_campaign_from_job(user.id, "job-p3-manuscript-only")
    assert exc.value.code == "job_not_ready"
    assert db.query(Campaign).filter(Campaign.job_id == "job-p3-manuscript-only").count() == 0

    untouched = db.query(Job).filter(Job.id == historical.id).first()
    assert untouched.status == "completed"
    assert untouched.blueprint_json is None
    assert untouched.campaign_s3_key == "campaigns/historical.md"
    db.close()

    with pytest.raises(CampaignCreateError) as historical_exc:
        create_campaign_from_job(user.id, historical.id)
    assert historical_exc.value.code == "missing_blueprint"


def _aligned_prose() -> str:
    return (
        f"# Salt on the Throne\n## Overview\n{_CAST}.\n"
        "Session 1 tide. Valdris drowns. Sahuagin contest the last dry street.\n"
        "stake conflict premise theme escalation consequence clock front.\n"
        "If the players talk, Mira helps. If they fail, the sluice opens.\n"
        "## Starting Hook\nMira slams the sigil down.\n"
        "## Session 1: Session 1 tide\n"
        "**Objectives:** Stop the floodgate sabotage.\n"
        "stealth social negotiate investigate.\n"
        "## Important NPCs\n"
        f"### Captain Mira\n{_CAST}.\nWant: crews live. Secret: she opened a vent.\n"
        "## Enemies and Creatures\nSahuagin\n"
        "## Campaign Challenges and Puzzles\nThree clues.\n"
        "## Possible Endings\nTwo endings.\n"
        "## Maps and Locations\nValdris Docks.\n"
        "## Rewards\nHarbor key. objective gm note treasure reward clue. DC 12 check.\n"
    )


def _aligned_llm(prompt, model=None, response_format=None):
    if "senior RPG campaign planner" in prompt:
        return json.dumps(_min_plan("simples"))
    return _aligned_prose()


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


def test_aligned_plan_write_revise_completes_with_a_stubbed_llm(
    db_setup, mock_redis, monkeypatch
):
    user, Session = db_setup
    saved: dict[str, str] = {}
    seen: dict[str, dict] = {}

    def save(content, filename):
        saved["content"] = content
        return {
            "file_url": "https://s3/campaigns/aligned.md",
            "s3_key": "campaigns/aligned.md",
        }

    create_job_record(
        job_id="job-p3-aligned",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    _patch_generation_io(monkeypatch, _aligned_llm)
    monkeypatch.setattr("tasks.campaign_tasks.save_campaign_to_s3", save)
    _usable_job_redis(mock_redis)
    mock_redis.hset(
        "rpg:job:job-p3-aligned",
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

    def run_generation(**kwargs):
        seen["result"] = process_campaign_generation(**kwargs)
        return seen["result"]

    monkeypatch.setattr("worker.process_campaign_generation", run_generation)
    monkeypatch.setattr("worker.send_campaign_complete_email", lambda *args, **kwargs: None)
    monkeypatch.setattr("worker.delete_s3_object", lambda *args, **kwargs: None)

    from worker import process_job

    process_job(mock_redis, "job-p3-aligned")

    result = seen["result"]
    assert result is not None
    assert result["pipeline"] == "plan-write-revise"
    assert result["plan_used"] is True
    assert result["blueprint_seed"]["title"] == "Salt on the Throne"
    assert result["blueprint_seed"]["sessions"][0]["title"] == "Session 1 tide"
    manuscript = saved["content"]
    for name in (
        "Captain Mira",
        "Tide Priest",
        "Sahuagin Envoy",
        "Dock Rat",
        "Faction 0",
        "Faction 1",
        "Valdris Docks",
        "Place 1",
        "Place 2",
        "Front 0",
        "Session 1 tide",
    ):
        assert name in manuscript

    response = build_api_response(
        "job-p3-aligned",
        get_status("job-p3-aligned", conn=mock_redis),
    )
    assert response["status"] == "completed"
    assert response["error_code"] is None

    db = Session()
    stored = db.query(Job).filter(Job.id == "job-p3-aligned").first()
    assert stored.status == "completed"
    assert json.loads(stored.blueprint_json)["title"] == "Salt on the Throne"
    db.close()

    campaign = create_campaign_from_job(user.id, "job-p3-aligned")
    assert campaign.title == "Salt on the Throne"


@pytest.fixture
def live_table(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    for path in (
        "services.play.sessions.SessionLocal",
        "services.play.gm.runtime.SessionLocal",
        "services.play.gm.actions.SessionLocal",
        "services.play.memory.SessionLocal",
    ):
        monkeypatch.setattr(path, Session)
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "mock")

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host-p3-play", email="host-p3-play@ex.com")
    guest = User(clerk_id="guest-p3-play", email="guest-p3-play@ex.com")
    db.add_all([host, guest])
    db.commit()
    for person in (host, guest):
        db.refresh(person)

    job = Job(
        id="job-p3-play",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps({"title": "Salt", "premise": "Storms gather."}),
        book_id="book-p3-regression-absent",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="book-p3-regression-absent",
        title="Salt",
        blueprint_json=job.blueprint_json,
        status="ready",
    )
    db.add(campaign)
    db.flush()
    chars = []
    for index, name in enumerate(["Mira", "Joren"]):
        character = CampaignCharacter(
            campaign_id=campaign.id,
            display_name=name,
            sheet_json=json.dumps({"name": name, "hp": 10}),
            sort_order=index,
            claimable=True,
        )
        db.add(character)
        chars.append(character)
    db.commit()
    for character in chars:
        db.refresh(character)
    db.refresh(campaign)

    game = create_game_session(host.id, campaign.id)
    join_game_session(guest.id, game.invite_code)
    claim_character(host.id, game.id, chars[0].id)
    claim_character(guest.id, game.id, chars[1].id)
    set_ready(host.id, game.id, True)
    set_ready(guest.id, game.id, True)
    start_game_session(host.id, game.id)

    payload = {"host": host, "session_id": game.id}
    db.close()
    yield payload


class _BookRuleLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[],
            narration="The climb DC is 18. Fog sits on the quay.",
        )


class _ProvenanceLookupLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "climb check"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(tool_calls=[], narration="Fog sits on the quay.")

    def narrate_after_tools(self, context, tool_results):
        return "Fog sits on the quay."


def _provenance_hit(**_):
    return {
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": "Climbing is an Athletics check.",
                "score": 0.81,
                "chunk_id": "c-prov",
                "page_start": 12,
                "page_end": 13,
            }
        ],
    }


def test_retrieval_weak_play_withholds_an_unbacked_book_rule(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_BookRuleLLM(),
        speak=False,
    )

    narration = result["narration"]
    assert "fog sits on the quay" in narration.lower()
    assert "The climb DC is 18." not in narration
    assert "18" not in narration


def test_supported_play_lookup_keeps_chunk_provenance(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_ProvenanceLookupLLM(),
        retrieve_fn=_provenance_hit,
        speak=False,
    )

    lookup = next(item for item in result["tool_results"] if item["name"] == "lookup_rules")
    payload = lookup["result"]["result"]
    assert payload["retrieval_weak"] is False
    excerpt = payload["excerpts"][0]
    assert excerpt["chunk_id"] == "c-prov"
    assert excerpt["page_start"] == 12
    assert excerpt["page_end"] == 13
    assert "fog sits on the quay" in result["narration"].lower()
