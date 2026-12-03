"""Turn Trace, logs, persisted observability, and Job traces omit sensitive bodies.

Seam: submit_player_action, deliver_session_opening, and process_campaign_generation.
Catches a prompt, sheet, GM Secret, Character-private knowledge string, or
retrieval chunk that shows up in a Turn Trace, its log lines, a persisted
observability payload, or a Job trace. Prompt, sheet, GM Secret, and chunk
canaries are not Character-private memories, so redaction of private memory
cannot hide them. Misses player-facing narration scrubbing.
"""

from __future__ import annotations

import json
import logging

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, GameEvent, Job, User
from services.job_status import build_api_response, get_status
from services.jobs_db import create_job_record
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
from tasks.campaign_tasks import process_campaign_generation
from tests.test_campaign_schema import _min_plan
from tests.test_job_blueprint_completion import _patch_generation_io

GM_SECRET = "GMSECRET-P505-VELUM-QUAY"
NPC_SECRET = "NPCSECRET-P505-DOCK-KEY"
SHEET_BODY = "SHEET-P505-RAW-EXCERPT"
PRIVATE_MEMORY = "MEMORY-P505-PRIVATE-MIRA-ONLY"
PROMPT_BODY = "PROMPT-P505-FULL-BODY-DO-NOT-LOG"
CHUNK_TEXT = "CHUNK-P505-ATHLETICS-BODY"
LOOKUP_TEXT = "CHUNK-P505-TIDE-TABLE-BODY"
QUERY_MARKER = "QUERY-P505-DO-NOT-LOG"
LOOKUP_QUERY = "LOOKUP-P505-QUERY-DO-NOT-LOG"
MANUSCRIPT_BODY = "MANUSCRIPT-P505-HARBOR-BODY"

# Owned by the test. A new body field on the trace fails even if scrub never saw it.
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
    "dc_source",
}
RETRIEVAL_KEYS = {"chunk_ids", "scores", "page_ranges", "retrieval_weak", "reason"}
BODY_KEYS = {
    "prompt",
    "messages",
    "actor_sheet",
    "blueprint",
    "blueprint_brief",
    "memories_gm",
    "memories_player",
    "secrets_gm",
    "gm_private",
    "sheet",
    "manuscript",
    "text",
    "query",
    "content",
    "raw_excerpt",
    "note",
    "notes",
}
JOB_TRACE_KEYS = {
    "prompt_versions",
    "templates_used",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "hard_gates",
}
TEMPLATE_IDS = {
    "plan",
    "overview",
    "session",
    "support",
    "revise",
    "fallback_full",
    "expand_retry",
}
GATE_CODES = {"invalid_blueprint", "blueprint_contradiction", "cross_system_concept"}

PLAY_BODIES = (
    GM_SECRET,
    NPC_SECRET,
    SHEET_BODY,
    PRIVATE_MEMORY,
    PROMPT_BODY,
    CHUNK_TEXT,
    LOOKUP_TEXT,
    QUERY_MARKER,
    LOOKUP_QUERY,
)
OPENING_BODIES = (GM_SECRET, NPC_SECRET, SHEET_BODY, PRIVATE_MEMORY, PROMPT_BODY)
JOB_BODIES = (GM_SECRET, SHEET_BODY, PROMPT_BODY, MANUSCRIPT_BODY)

OPENING_RETRIEVAL = {
    "chunk_ids": ["climb-athletics"],
    "scores": [0.81],
    "page_ranges": [{"page_start": 40, "page_end": 41}],
    "retrieval_weak": False,
    "reason": None,
}
LOOKUP_RETRIEVAL = {
    "chunk_ids": ["tide-table"],
    "scores": [0.55],
    "page_ranges": [{"page_start": 3, "page_end": 4}],
    "retrieval_weak": False,
    "reason": None,
}


def _arm_caplog(caplog):
    """Alembic fileConfig disables loggers created at collection time."""
    logging.disable(logging.NOTSET)
    root = logging.getLogger()
    root.disabled = False
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            logger.disabled = False
    caplog.set_level(logging.INFO)


def _assert_absent(blob: str, needles: tuple[str, ...]) -> None:
    for needle in needles:
        assert needle not in blob


def _assert_turn_trace_metadata(obs: dict, needles: tuple[str, ...]) -> None:
    assert isinstance(obs, dict)
    assert set(obs) <= TURN_TRACE_KEYS
    assert BODY_KEYS.isdisjoint(obs)
    dumped = json.dumps(obs)
    _assert_absent(dumped, needles)
    for record in obs.get("retrievals") or []:
        assert set(record) == RETRIEVAL_KEYS
        _assert_absent(json.dumps(record), needles)


def _persisted_turn_traces(Session, session_id: str) -> list[dict]:
    db = Session()
    try:
        rows = (
            db.query(GameEvent)
            .filter(GameEvent.game_session_id == session_id)
            .order_by(GameEvent.seq)
            .all()
        )
        traces = []
        for row in rows:
            payload = json.loads(row.payload_json or "{}")
            if isinstance(payload, dict) and isinstance(payload.get("observability"), dict):
                traces.append(payload["observability"])
        return traces
    finally:
        db.close()


class _PoisonedLLM:
    """Stub whose usage payload carries the prompt and the sheet."""

    def __init__(self, *, narration: str, tool_calls: list[dict] | None = None):
        self.narration = narration
        self.tool_calls = tool_calls or []
        self.context = None
        self.last_observability = {
            "provider": "stub",
            "model": "stub-model",
            "latency_ms": 42,
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "prompt": PROMPT_BODY,
            "messages": [
                {"role": "system", "content": PROMPT_BODY},
                {"role": "user", "content": f"{SHEET_BODY} {GM_SECRET}"},
            ],
            "actor_sheet": {"raw_excerpt": SHEET_BODY},
        }

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(tool_calls=self.tool_calls, narration=self.narration)

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(tool_calls=[], narration=self.narration)


def _retrieve(*, book_id, query, top_k=4, category=None, **_):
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
    return {
        "book_id": book_id,
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": CHUNK_TEXT,
                "score": 0.81,
                "chunk_id": "climb-athletics",
                "page_start": 40,
                "page_end": 41,
            }
        ],
    }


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
    host = User(clerk_id="host-leak", email="host-leak@ex.com")
    p2 = User(clerk_id="p2-leak", email="p2-leak@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint = {
        "title": "Salt",
        "premise": "Storms gather over the flats.",
        "secrets_gm": [GM_SECRET],
        "npcs": [
            {
                "name": "Harbormaster Voss",
                "role": "dock official",
                "secret": NPC_SECRET,
            }
        ],
        "locations": [{"name": "Harbor Watch"}],
    }
    job = Job(
        id="job-non-leak-table",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(blueprint),
        book_id="bk_leak",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_leak",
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
            sheet_json=json.dumps(
                {"name": name, "hp": 10, "raw_excerpt": SHEET_BODY}
            ),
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
    db.close()

    yield {
        "Session": Session,
        "host": host,
        "campaign": campaign,
        "chars": chars,
        "session_id": game.id,
    }


def _plant_private_memory(live_table) -> None:
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        character_id=live_table["chars"][0].id,
        content=PRIVATE_MEMORY,
        kind="secret",
    )


def _assert_saved_traces(live_table, needles: tuple[str, ...]) -> list[dict]:
    saved = _persisted_turn_traces(live_table["Session"], live_table["session_id"])
    assert saved
    for obs in saved:
        _assert_turn_trace_metadata(obs, needles)
    return saved


def test_play_turn_trace_omits_prompts_sheets_secrets_and_chunk_text(live_table, caplog):
    _arm_caplog(caplog)
    _plant_private_memory(live_table)
    start_game_session(live_table["host"].id, live_table["session_id"])

    llm = _PoisonedLLM(
        narration=(
            "The tide holds along the salt pier while the table waits "
            "for a clearer sign from the water."
        ),
        tool_calls=[{"name": "lookup_rules", "args": {"query": LOOKUP_QUERY}}],
    )
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        f"I look along the waterline. {QUERY_MARKER}",
        llm=llm,
        speak=False,
        retrieve_fn=_retrieve,
    )

    loaded = json.dumps(
        {
            "brief": llm.context["blueprint_brief"],
            "blueprint": llm.context["blueprint"],
            "sheet": llm.context["actor_sheet"],
            "memories_gm": llm.context["memories_gm"],
            "rules": llm.context["rules_excerpts"],
            "prompt": llm.last_observability,
        }
    )
    for body in (GM_SECRET, NPC_SECRET, SHEET_BODY, PRIVATE_MEMORY, PROMPT_BODY, CHUNK_TEXT):
        assert body in loaded

    obs = result["observability"]
    assert obs["retrieval_weak"] is False
    assert obs["retrievals"] == [OPENING_RETRIEVAL, LOOKUP_RETRIEVAL]
    _assert_turn_trace_metadata(obs, PLAY_BODIES)

    saved = _assert_saved_traces(live_table, PLAY_BODIES)
    play_saved = next(item for item in saved if item.get("purpose") == "gm_turn")
    assert play_saved["request_id"] == obs["request_id"]
    assert play_saved["retrievals"] == [OPENING_RETRIEVAL, LOOKUP_RETRIEVAL]

    assert f"gm_turn request_id={obs['request_id']}" in caplog.text
    correlated = [
        rec.getMessage()
        for rec in caplog.records
        if rec.getMessage().startswith("retrieval.typed")
        and f"request_id={obs['request_id']}" in rec.getMessage()
    ]
    assert any("chunk_ids=['climb-athletics']" in line for line in correlated)
    assert any("chunk_ids=['tide-table']" in line for line in correlated)
    _assert_absent(caplog.text, PLAY_BODIES)


def test_opening_turn_trace_omits_prompts_sheets_secrets_and_private_knowledge(
    live_table, caplog
):
    _arm_caplog(caplog)
    _plant_private_memory(live_table)
    start_game_session(live_table["host"].id, live_table["session_id"])

    from services.play.gm.opening import deliver_session_opening

    llm = _PoisonedLLM(
        narration=(
            "The salt wind crosses the empty pier and the table takes its seats. "
            "No one has spoken the first question yet, and the water keeps its own counsel."
        ),
    )
    result = deliver_session_opening(live_table["session_id"], llm=llm)

    loaded = json.dumps(
        {
            "brief": llm.context["blueprint_brief"],
            "blueprint": llm.context["blueprint"],
            "memories_gm": llm.context["memories_gm"],
            "prompt": llm.last_observability,
        }
    )
    for body in OPENING_BODIES:
        assert body in loaded

    obs = result["observability"]
    assert obs["purpose"] == "session_opening"
    _assert_turn_trace_metadata(obs, OPENING_BODIES)
    for record in obs.get("retrievals") or []:
        assert "text" not in record
        assert "query" not in record

    saved = _assert_saved_traces(live_table, OPENING_BODIES)
    opening_saved = next(
        item for item in saved if item.get("request_id") == obs["request_id"]
    )
    assert opening_saved["purpose"] == "session_opening"
    assert f"gm_opening request_id={obs['request_id']}" in caplog.text
    _assert_absent(caplog.text, OPENING_BODIES)


def _faithful_manuscript() -> str:
    return (
        "# Salt on the Throne\n"
        "## Overview\n"
        "Captain Mira, Tide Priest, Sahuagin Envoy, and Dock Rat meet "
        "Faction 0 and Faction 1 at Valdris Docks, Place 1, and Place 2 while Front 0 advances.\n"
        f"{MANUSCRIPT_BODY}\n"
        "## Session 1\nHarbor.\n"
    )


def test_job_trace_omits_full_prompts_sheets_and_gm_secret(monkeypatch, mock_redis, caplog):
    _arm_caplog(caplog)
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
    user = User(
        clerk_id="host-job-leak",
        email="host-job-leak@example.com",
        plan="free",
        credits_balance=10,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()

    create_job_record(
        job_id="job-non-leakage",
        user_id=user.id,
        complexity="simples",
        language="en",
        filename="book.pdf",
        credits_charged=0,
    )
    prompts: list[str] = []

    def llm(prompt, model=None, response_format=None):
        prompts.append(prompt)
        llm.last_observability = {
            "latency_ms": 10,
            "prompt_tokens": 3,
            "completion_tokens": 1,
            "prompt": prompt,
        }
        if "senior RPG campaign planner" in prompt:
            plan = _min_plan("simples")
            plan["secrets_gm"] = [GM_SECRET]
            plan["npcs"][0]["secret"] = GM_SECRET
            return json.dumps(plan)
        return _faithful_manuscript()

    _patch_generation_io(monkeypatch, llm)
    monkeypatch.setattr(
        "services.rag.context_packer.pack_campaign_context",
        lambda *args, **kwargs: {
            "book_context": (
                "The city of Valdris drowns beneath the Sahuagin Court. "
                + PROMPT_BODY
            ),
            "key_terms": ["Valdris", "Sahuagin"],
            "chunks_used": 2,
            "token_count": 120,
            "setting": "Valdris",
        },
    )
    monkeypatch.setattr(
        "tasks.campaign_tasks._process_character_sheets",
        lambda job_id, keys, preset: (
            [{"name": "Aldric", "raw_excerpt": SHEET_BODY}],
            f"Name: Aldric.\n{SHEET_BODY}",
            ["Aldric"],
        ),
    )

    result = process_campaign_generation(
        job_id="job-non-leakage",
        file_url="https://s3/book.pdf",
        filename="book.pdf",
        target_language="en",
        campaign_complexity="simples",
        system_preset="generic",
        theme="sunken city",
        use_character_sheets=True,
        sheet_s3_keys=["sheets/aldric.pdf"],
    )

    assert result is not None
    assert prompts
    assert all(len(prompt) > 200 for prompt in prompts)
    assert any(PROMPT_BODY in prompt for prompt in prompts)
    assert any(SHEET_BODY in prompt for prompt in prompts)
    assert any(GM_SECRET in prompt for prompt in prompts)

    trace = result["generation_trace"]
    assert {"prompt_versions", "templates_used", "hard_gates"} <= set(trace)
    assert set(trace) <= JOB_TRACE_KEYS
    assert set(trace["templates_used"]) <= TEMPLATE_IDS
    for entry in trace["prompt_versions"].values():
        assert set(entry) == {"version", "sha256"}
        assert len(entry["sha256"]) == 64
    for gate in trace["hard_gates"]:
        assert set(gate) == {"code", "outcome"}
        assert gate["code"] in GATE_CODES
        assert gate["outcome"] in {"pass", "fail"}

    dumped = json.dumps(trace)
    _assert_absent(dumped, JOB_BODIES)
    for prompt in prompts:
        assert prompt not in dumped
        assert prompt not in caplog.text

    assert "job_generation job_id=job-non-leakage" in caplog.text
    _assert_absent(caplog.text, JOB_BODIES)

    saved_status = get_status("job-non-leakage", conn=mock_redis)
    raw = saved_status["generation_trace"]
    assert isinstance(raw, str)
    _assert_absent(raw, JOB_BODIES)
    for prompt in prompts:
        assert prompt not in raw

    api = build_api_response("job-non-leakage", saved_status)
    assert api["generation_trace"]["hard_gates"] == trace["hard_gates"]
    _assert_absent(json.dumps(api["generation_trace"]), JOB_BODIES)
