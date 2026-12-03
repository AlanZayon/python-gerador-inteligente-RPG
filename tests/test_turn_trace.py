"""Play turns and session openings emit a safe Turn Trace.

Seam: submit_player_action and deliver_session_opening with a stub LLM.
Catches a turn whose returned or persisted observability drops request_id,
Prompt Version, or context-builder versions, and a trace that keeps a prompt
body, sheet, GM Secret, or Character-private knowledge.
Retrieval correlation is tests/test_retrieval_correlation.py. Misses Job traces.
"""

from __future__ import annotations

import json
import logging
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, Job, User
from services.play.gm import submit_player_action
from services.play.gm.mock_llm import LLMTurn
from services.play.memory import write_memory
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)

GM_SECRET = "GMSECRET-VELUM-TOKEN"
SHEET_BODY = "SHEET-PRIVATE-EXCERPT-77"
PRIVATE_MEMORY = "MEMORY-PRIVATE-ONLY-MIRA"
TOOL_ARG_BODY = "SECRET-TOOL-ARG-BODY"
PROMPT_BODY = "You are the Game Master Runtime"

# Safe Turn Trace allowlist. Bodies and private text are not fields.
TURN_TRACE_KEYS = {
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
}

SENSITIVE = (GM_SECRET, SHEET_BODY, PRIVATE_MEMORY, TOOL_ARG_BODY, PROMPT_BODY)


def _arm_caplog(caplog):
    """Alembic fileConfig disables loggers created at collection time."""
    logging.disable(logging.NOTSET)
    root = logging.getLogger()
    root.disabled = False
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            logger.disabled = False
    caplog.set_level(logging.INFO)


class _TracedLLM:
    """Stub that reports usage and keeps the assembled context."""

    def __init__(self, *, tool_calls: list[dict] | None = None, narration: str):
        self.tool_calls = tool_calls or []
        self.narration = narration
        self.context = None
        self.last_observability = {
            "purpose": "gm_turn",
            "provider": "stub",
            "model": "stub-model",
            "latency_ms": 42,
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "prompt": PROMPT_BODY + " " + GM_SECRET,
            "actor_sheet": {"raw_excerpt": SHEET_BODY},
        }

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(tool_calls=self.tool_calls, narration=self.narration)


def _narration_observability(result: dict) -> dict:
    event = next(item for item in result["events"] if item["type"] == "gm_narration")
    return event["payload"]["observability"]


def _assert_no_sensitive_bodies(obs: dict, event_obs: dict, caplog_text: str) -> None:
    published = json.dumps({"observability": obs, "event": event_obs})
    for secret in SENSITIVE:
        assert secret not in published
        assert secret not in caplog_text
    assert set(obs) <= TURN_TRACE_KEYS
    assert set(event_obs) <= TURN_TRACE_KEYS
    for key in ("blueprint_brief", "actor_sheet", "messages", "prompt", "memories_gm", "note"):
        assert key not in obs
        assert key not in event_obs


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
        "services.play.gm.opening.SessionLocal",
        "services.play.memory.SessionLocal",
    ):
        monkeypatch.setattr(path, Session)
    monkeypatch.setattr("services.play.gm.runtime.retrieve_gm_rules", lambda **kwargs: [])
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "mock")
    monkeypatch.setenv("GM_LLM_PROVIDER", "mock")

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host-trace", email="host-trace@ex.com")
    p2 = User(clerk_id="p2-trace", email="p2-trace@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint = {
        "title": "Salt",
        "premise": "Storms gather over the flats.",
        "secrets_gm": [GM_SECRET],
        "locations": [{"name": "Harbor Watch"}],
    }
    job = Job(
        id="job-turn-trace",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(blueprint),
        book_id="bk_trace",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_trace",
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
    join_game_session(p2.id, game.invite_code)
    claim_character(host.id, game.id, chars[0].id)
    claim_character(p2.id, game.id, chars[1].id)
    set_ready(host.id, game.id, True)
    set_ready(p2.id, game.id, True)
    start_game_session(host.id, game.id)
    db.close()

    yield {
        "Session": Session,
        "host": host,
        "campaign": campaign,
        "chars": chars,
        "session_id": game.id,
    }


def _plant_private_bodies(live_table) -> None:
    Session = live_table["Session"]
    db = Session()
    character = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.id == live_table["chars"][0].id)
        .one()
    )
    character.sheet_json = json.dumps(
        {"name": "Mira", "class": "Rogue", "raw_excerpt": SHEET_BODY}
    )
    db.commit()
    db.close()
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        character_id=live_table["chars"][0].id,
        content=PRIVATE_MEMORY,
    )


def test_play_turn_trace_carries_request_id_versions_tools_and_usage(live_table, caplog):
    _arm_caplog(caplog)
    _plant_private_bodies(live_table)
    llm = _TracedLLM(
        tool_calls=[
            {
                "name": "update_world_state",
                "args": {
                    "patch": {
                        "location": TOOL_ARG_BODY,
                        "scene": "Night watch",
                    }
                },
            }
        ],
        narration=(
            "The tide holds along the salt pier while the table waits "
            "for a clearer sign from the water."
        ),
    )
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline.",
        llm=llm,
        speak=False,
    )

    loaded = json.dumps(
        {
            "brief": llm.context["blueprint_brief"],
            "sheet": llm.context["actor_sheet"],
            "memories_gm": llm.context["memories_gm"],
        }
    )
    assert GM_SECRET in loaded
    assert SHEET_BODY in loaded
    assert PRIVATE_MEMORY in loaded

    obs = result["observability"]
    event_obs = _narration_observability(result)
    assert uuid.UUID(obs["request_id"])
    assert event_obs["request_id"] == obs["request_id"]
    assert obs["purpose"] == "gm_turn"
    assert event_obs["purpose"] == "gm_turn"
    assert obs["prompt_version"] == "1"
    assert obs["memory_brief_version"] == "1"
    assert obs["rules_context_version"] == "1"
    assert obs["brief_version"] == "1"
    assert event_obs["prompt_version"] == "1"
    assert event_obs["memory_brief_version"] == "1"
    assert event_obs["rules_context_version"] == "1"
    assert event_obs["brief_version"] == "1"
    assert obs["latency_ms"] == 42
    assert obs["prompt_tokens"] == 11
    assert obs["completion_tokens"] == 7
    assert event_obs["latency_ms"] == 42
    assert event_obs["prompt_tokens"] == 11
    assert event_obs["completion_tokens"] == 7
    assert obs["tool_validation"] == {
        "accepted": 0,
        "rejected": 1,
        "outcomes": [
            {
                "tool": "update_world_state",
                "outcome": "rejected",
                "reason": "unknown_entity",
            }
        ],
    }
    assert event_obs["tool_validation"] == obs["tool_validation"]
    assert f"request_id={obs['request_id']}" in caplog.text
    assert "prompt_version=1" in caplog.text
    assert "memory_brief_version=1" in caplog.text
    assert "rules_context_version=1" in caplog.text
    assert "prompt_tokens=11" in caplog.text
    assert "completion_tokens=7" in caplog.text
    _assert_no_sensitive_bodies(obs, event_obs, caplog.text)


def test_opening_turn_trace_carries_request_id_versions_and_usage(live_table, caplog):
    _arm_caplog(caplog)
    _plant_private_bodies(live_table)
    from services.play.gm.opening import deliver_session_opening

    llm = _TracedLLM(
        narration=(
            "The salt wind crosses the empty pier and the table takes its seats. "
            "No one has spoken the first question yet, and the water keeps its own counsel."
        ),
    )
    result = deliver_session_opening(live_table["session_id"], llm=llm)

    loaded = json.dumps(
        {
            "brief": llm.context["blueprint_brief"],
            "memories_gm": llm.context["memories_gm"],
        }
    )
    assert GM_SECRET in loaded
    assert PRIVATE_MEMORY in loaded

    obs = result["observability"]
    event_obs = _narration_observability(result)
    assert uuid.UUID(obs["request_id"])
    assert event_obs["request_id"] == obs["request_id"]
    assert obs["purpose"] == "session_opening"
    assert event_obs["purpose"] == "session_opening"
    assert obs["prompt_version"] == "1"
    assert obs["memory_brief_version"] == "1"
    assert obs["brief_version"] == "1"
    assert "rules_context_version" not in obs
    assert "rules_context_version" not in event_obs
    assert event_obs["prompt_version"] == "1"
    assert event_obs["memory_brief_version"] == "1"
    assert obs["latency_ms"] == 42
    assert obs["prompt_tokens"] == 11
    assert obs["completion_tokens"] == 7
    assert event_obs["latency_ms"] == 42
    assert event_obs["prompt_tokens"] == 11
    assert event_obs["completion_tokens"] == 7
    assert obs["tool_validation"] == {"accepted": 0, "rejected": 0, "outcomes": []}
    assert event_obs["tool_validation"] == obs["tool_validation"]
    assert f"request_id={obs['request_id']}" in caplog.text
    assert "prompt_version=1" in caplog.text
    assert "memory_brief_version=1" in caplog.text
    assert "rules_context_version=" not in caplog.text
    assert "prompt_tokens=11" in caplog.text
    _assert_no_sensitive_bodies(obs, event_obs, caplog.text)
