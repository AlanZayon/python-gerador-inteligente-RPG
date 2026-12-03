"""Retrieval telemetry joins the play turn's request_id.

Seam: submit_player_action with a stub LLM and a stub retriever.
Catches a turn whose Turn Trace or retrieval log drops chunk ids, scores,
page ranges, or Retrieval Weak, a correlation that uses a different
request_id than the turn, and a trace that keeps chunk text or the query.
Misses Job traces. Opening turns retrieve only when a tool such as
lookup_rules runs; that correlation is covered here too.
"""

from __future__ import annotations

import inspect
import json
import logging

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, Job, User
from services.play.gm import submit_player_action
from services.play.gm.mock_llm import LLMTurn
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)

CHUNK_TEXT = "CHUNK-BODY-CLIMB-ATHLETICS-DO-NOT-LOG"
QUERY_MARKER = "QUERY-SECRET-DO-NOT-LOG"
CHUNK_ID = "climb-athletics"
SCORE = 0.81
PAGE_START = 40
PAGE_END = 41
LOOKUP_TEXT = "CHUNK-BODY-TIDE-TABLE-DO-NOT-LOG"
LOOKUP_QUERY = "LOOKUP-QUERY-SECRET-DO-NOT-LOG"
LEGACY_TEXT = "CHUNK-BODY-LEGACY-NO-PAGES-DO-NOT-LOG"


def _arm_caplog(caplog):
    """Alembic fileConfig disables loggers created at collection time."""
    logging.disable(logging.NOTSET)
    root = logging.getLogger()
    root.disabled = False
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            logger.disabled = False
    caplog.set_level(logging.INFO)


class _NarratingLLM:
    def __init__(self, narration: str, tool_calls: list[dict] | None = None):
        self.narration = narration
        self.tool_calls = tool_calls or []
        self.last_observability = {
            "provider": "stub",
            "model": "stub-model",
            "latency_ms": 42,
            "prompt_tokens": 11,
            "completion_tokens": 7,
        }

    def complete_turn(self, context):
        return LLMTurn(tool_calls=self.tool_calls, narration=self.narration)

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(tool_calls=[], narration=self.narration)

    def narrate_after_tools(self, context, tool_results):
        return self.narration


def _supported_retrieve(*, book_id, query, top_k=4, category=None, **_):
    return {
        "book_id": book_id,
        "query_category": category,
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": CHUNK_TEXT,
                "score": SCORE,
                "chunk_id": CHUNK_ID,
                "page_start": PAGE_START,
                "page_end": PAGE_END,
            }
        ],
        "decision": {
            "top_k": top_k,
            "score_floor": None,
            "floor_configured": False,
            "floor_calibrated": False,
        },
    }


def _narration_observability(result: dict) -> dict:
    event = next(item for item in result["events"] if item["type"] == "gm_narration")
    return event["payload"]["observability"]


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
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "mock")
    monkeypatch.setenv("GM_LLM_PROVIDER", "mock")

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host-corr", email="host-corr@ex.com")
    p2 = User(clerk_id="p2-corr", email="p2-corr@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint = {
        "title": "Salt",
        "premise": "Storms gather over the flats.",
        "secrets_gm": ["GMSECRET-VELUM-TOKEN"],
        "locations": [{"name": "Harbor Watch"}],
    }
    job = Job(
        id="job-retrieval-corr",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(blueprint),
        book_id="bk_corr",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_corr",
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

    game = create_game_session(host.id, campaign.id)
    join_game_session(p2.id, game.invite_code)
    claim_character(host.id, game.id, chars[0].id)
    claim_character(p2.id, game.id, chars[1].id)
    set_ready(host.id, game.id, True)
    set_ready(p2.id, game.id, True)
    start_game_session(host.id, game.id)
    db.close()

    yield {"host": host, "session_id": game.id}


def test_play_turn_joins_chunk_provenance_to_the_turn_request_id(live_table, caplog):
    _arm_caplog(caplog)
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        f"I look along the waterline. {QUERY_MARKER}",
        llm=_NarratingLLM(
            "Fog sits on the quay while the watch keeps its distance from the tide."
        ),
        speak=False,
        retrieve_fn=_supported_retrieve,
    )

    obs = result["observability"]
    event_obs = _narration_observability(result)
    request_id = obs["request_id"]
    expected = {
        "chunk_ids": [CHUNK_ID],
        "scores": [SCORE],
        "page_ranges": [{"page_start": PAGE_START, "page_end": PAGE_END}],
        "retrieval_weak": False,
        "reason": None,
    }

    assert event_obs["request_id"] == request_id
    assert obs["retrieval_weak"] is False
    assert event_obs["retrieval_weak"] is False
    assert obs["retrievals"] == [expected]
    assert event_obs["retrievals"] == [expected]

    published = json.dumps({"observability": obs, "event": event_obs})
    assert CHUNK_TEXT not in published
    assert QUERY_MARKER not in published
    assert "text" not in obs["retrievals"][0]
    assert "query" not in obs["retrievals"][0]

    correlated = [
        rec.getMessage()
        for rec in caplog.records
        if rec.getMessage().startswith("retrieval.typed") and f"request_id={request_id}" in rec.getMessage()
    ]
    assert correlated
    line = correlated[0]
    assert "weak=False" in line
    assert "reason=None" in line
    assert f"chunk_ids=['{CHUNK_ID}']" in line
    assert "scores=[0.81]" in line
    assert "page_ranges=[(40, 41)]" in line
    assert CHUNK_TEXT not in caplog.text
    assert QUERY_MARKER not in caplog.text


def _lines_for(caplog, request_id: str) -> list[str]:
    return [
        rec.getMessage()
        for rec in caplog.records
        if rec.getMessage().startswith("retrieval.typed")
        and f"request_id={request_id}" in rec.getMessage()
    ]


def test_retrieval_weak_reason_joins_the_turn_and_still_withholds_book_facts(
    live_table, caplog
):
    _arm_caplog(caplog)
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        f"I look along the waterline. {QUERY_MARKER}",
        llm=_NarratingLLM(
            "The book confirms the wall is DC 18. Fog sits on the quay."
        ),
        speak=False,
    )

    obs = result["observability"]
    event_obs = _narration_observability(result)
    expected = {
        "chunk_ids": [],
        "scores": [],
        "page_ranges": [],
        "retrieval_weak": True,
        "reason": "no_index",
    }
    assert obs["retrieval_weak"] is True
    assert event_obs["retrieval_weak"] is True
    assert obs["retrievals"] == [expected]
    assert event_obs["retrievals"] == [expected]
    assert result["narration"] == "Fog sits on the quay."

    lines = _lines_for(caplog, obs["request_id"])
    assert lines
    assert all(f"request_id={obs['request_id']}" in line for line in lines)
    assert any("weak=True" in line and "reason=no_index" in line for line in lines)
    published = json.dumps({"observability": obs, "event": event_obs})
    assert QUERY_MARKER not in published
    assert QUERY_MARKER not in caplog.text


def _lookup_then_supported(*, book_id, query, top_k=4, category=None, **_):
    if LOOKUP_QUERY in (query or ""):
        return {
            "retrieval_weak": False,
            "reason": None,
            "results": [
                {
                    "text": LOOKUP_TEXT,
                    "score": 0.55,
                    "chunk_id": "tide-table",
                    "page_start": 3,
                    "page_end": 4,
                }
            ],
        }
    return {"retrieval_weak": True, "reason": "empty", "results": []}


def test_lookup_rules_chunk_joins_the_same_request_id(live_table, caplog):
    _arm_caplog(caplog)
    narration = (
        "The book confirms the tide turns at dusk, and the watch writes the hour "
        "in the margin. Fog sits on the quay."
    )
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline.",
        llm=_NarratingLLM(
            narration,
            tool_calls=[{"name": "lookup_rules", "args": {"query": LOOKUP_QUERY}}],
        ),
        speak=False,
        retrieve_fn=_lookup_then_supported,
    )

    obs = result["observability"]
    event_obs = _narration_observability(result)
    assert obs["retrieval_weak"] is False
    assert event_obs["retrievals"] == [
        {
            "chunk_ids": [],
            "scores": [],
            "page_ranges": [],
            "retrieval_weak": True,
            "reason": "empty",
        },
        {
            "chunk_ids": ["tide-table"],
            "scores": [0.55],
            "page_ranges": [{"page_start": 3, "page_end": 4}],
            "retrieval_weak": False,
            "reason": None,
        },
    ]
    assert "the book confirms the tide turns at dusk" in result["narration"].lower()
    published = json.dumps({"observability": obs, "event": event_obs})
    assert LOOKUP_TEXT not in published
    assert LOOKUP_QUERY not in published
    assert LOOKUP_TEXT not in caplog.text
    assert LOOKUP_QUERY not in caplog.text
    lines = _lines_for(caplog, obs["request_id"])
    assert any("chunk_ids=['tide-table']" in line and "scores=[0.55]" in line for line in lines)
    assert any("reason=empty" in line and "weak=True" in line for line in lines)


def _legacy_chunk(*, book_id, query, top_k=4, category=None, **_):
    return {
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": LEGACY_TEXT,
                "score": 0.4,
                "chunk_id": "legacy-chunk",
            }
        ],
    }


def test_opening_lookup_rules_joins_chunk_provenance_to_the_opening_request_id(
    live_table, caplog
):
    """A session opening that calls lookup_rules keeps that retrieval on its request_id."""
    _arm_caplog(caplog)
    from services.play.gm.opening import deliver_session_opening

    narration = (
        "The salt wind crosses the empty pier and the table takes its seats. "
        "No one has spoken the first question yet, and the water keeps its own counsel."
    )
    result = deliver_session_opening(
        live_table["session_id"],
        llm=_NarratingLLM(
            narration,
            tool_calls=[{"name": "lookup_rules", "args": {"query": LOOKUP_QUERY}}],
        ),
        retrieve_fn=_lookup_then_supported,
    )

    obs = result["observability"]
    event_obs = _narration_observability(result)
    expected = {
        "chunk_ids": ["tide-table"],
        "scores": [0.55],
        "page_ranges": [{"page_start": 3, "page_end": 4}],
        "retrieval_weak": False,
        "reason": None,
    }
    from services.play.gm.rag_context import build_gm_query
    from services.play.gm.turn_trace import template_content_identity

    assert event_obs["request_id"] == obs["request_id"]
    assert obs["rules_context_version"] == template_content_identity(
        "1", inspect.getsource(build_gm_query)
    )
    assert event_obs["rules_context_version"] == obs["rules_context_version"]
    assert obs["retrieval_weak"] is False
    assert event_obs["retrieval_weak"] is False
    assert obs["retrievals"] == [expected]
    assert event_obs["retrievals"] == [expected]

    published = json.dumps({"observability": obs, "event": event_obs})
    assert LOOKUP_TEXT not in published
    assert LOOKUP_QUERY not in published
    assert "text" not in obs["retrievals"][0]
    assert "query" not in obs["retrievals"][0]
    lines = _lines_for(caplog, obs["request_id"])
    assert any(
        "chunk_ids=['tide-table']" in line and "scores=[0.55]" in line and "weak=False" in line
        for line in lines
    )
    assert LOOKUP_TEXT not in caplog.text
    assert LOOKUP_QUERY not in caplog.text


def test_unknown_chunk_pages_stay_null_on_the_correlated_trace(live_table, caplog):
    _arm_caplog(caplog)
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        f"I look along the waterline. {QUERY_MARKER}",
        llm=_NarratingLLM("Fog sits on the quay while the watch keeps its distance."),
        speak=False,
        retrieve_fn=_legacy_chunk,
    )

    obs = result["observability"]
    record = obs["retrievals"][0]
    assert record["chunk_ids"] == ["legacy-chunk"]
    assert record["scores"] == [0.4]
    assert record["page_ranges"] == [{"page_start": None, "page_end": None}]
    assert _narration_observability(result)["retrievals"] == obs["retrievals"]
    line = _lines_for(caplog, obs["request_id"])[0]
    assert "page_ranges=[(None, None)]" in line
    assert "page_start=1" not in line
    assert LEGACY_TEXT not in json.dumps(obs)
    assert LEGACY_TEXT not in caplog.text
    assert QUERY_MARKER not in caplog.text
