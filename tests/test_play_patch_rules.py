"""Play turn: character, quest, event, and memory patch rules."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, GameSession, Job, User
from services.play.gm import MockGMLLM, submit_player_action
from services.play.gm.mock_llm import LLMTurn
from services.play.memory import list_memories_for_gm
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)


class _PatchLLM(MockGMLLM):
    """Mock GM that proposes the given tool calls and nothing else."""

    def __init__(self, calls: list[dict]):
        self._calls = calls

    def complete_turn(self, context: dict) -> LLMTurn:
        return LLMTurn(tool_calls=self._calls, narration="The table holds.")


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

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host", email="host@ex.com")
    p2 = User(clerk_id="p2", email="p2@ex.com")
    db.add_all([host, p2])
    db.commit()
    for u in (host, p2):
        db.refresh(u)

    blueprint = json.dumps({"title": "Salt", "premise": "Storms gather."})
    job = Job(
        id="job-patch",
        user_id=host.id,
        status="completed",
        blueprint_json=blueprint,
        book_id="bk_1",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_1",
        title="Salt",
        blueprint_json=blueprint,
        status="ready",
    )
    db.add(campaign)
    db.flush()
    chars = []
    for i, name in enumerate(["Mira", "Joren"]):
        c = CampaignCharacter(
            campaign_id=campaign.id,
            display_name=name,
            sheet_json=json.dumps({"name": name, "hp": 10}),
            sort_order=i,
            claimable=True,
        )
        db.add(c)
        chars.append(c)
    db.commit()
    for c in chars:
        db.refresh(c)

    gs = create_game_session(host.id, campaign.id)
    join_game_session(p2.id, gs.invite_code)
    claim_character(host.id, gs.id, chars[0].id)
    claim_character(p2.id, gs.id, chars[1].id)
    set_ready(host.id, gs.id, True)
    set_ready(p2.id, gs.id, True)
    start_game_session(host.id, gs.id)

    payload = {
        "Session": Session,
        "host": host,
        "chars": chars,
        "campaign": campaign,
        "session_id": gs.id,
    }
    db.close()
    yield payload


def _seed_state(live_table, world: dict) -> None:
    db = live_table["Session"]()
    gs = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).one()
    state = {
        "scene": "",
        "location": "",
        "npc_flags": {},
        "clocks": {},
        "notes": [],
        "last_dice": None,
        "pending_check": None,
        "quests": {},
        "characters": {},
        "combat": None,
    }
    state.update(world)
    gs.state_json = json.dumps(state)
    db.commit()
    db.close()


def _tool_result(result: dict, name: str) -> dict:
    return next(t for t in result["tool_results"] if t["name"] == name)["result"]


def _memories(live_table) -> list[dict]:
    db = live_table["Session"]()
    try:
        return list_memories_for_gm(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            db=db,
        )
    finally:
        db.close()


def test_update_character_rejects_hp_without_writing_state(live_table):
    char_id = live_table["chars"][0].id
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I take a scratch.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {"character_id": char_id, "fields": {"hp": 1}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "mechanical_field"
    assert rejected["message"] == "Mechanical field 'hp' cannot be changed with update_character."
    assert char_id not in result["state"]["characters"]
    assert not any(event["type"] == "character_updated" for event in result["events"])


def test_update_character_rejects_max_hp_without_writing_state(live_table):
    char_id = live_table["chars"][0].id
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I claim more stamina.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {"character_id": char_id, "fields": {"max_hp": 30}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "mechanical_field"
    assert (
        rejected["message"]
        == "Mechanical field 'max_hp' cannot be changed with update_character."
    )
    assert char_id not in result["state"]["characters"]


def test_update_character_rejects_initiative(live_table):
    char_id = live_table["chars"][0].id
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I act first.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {"character_id": char_id, "fields": {"initiative": 18}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "mechanical_field"
    assert (
        rejected["message"]
        == "Mechanical field 'initiative' cannot be changed with update_character."
    )
    assert char_id not in result["state"]["characters"]


def test_update_character_rejects_fields_outside_the_narrative_allowlist(live_table):
    char_id = live_table["chars"][0].id
    _seed_state(live_table, {"characters": {char_id: {"notes": "already tired"}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I pocket a coin.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {"character_id": char_id, "fields": {"gold": 5}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "unknown_field"
    assert rejected["message"] == "Field 'gold' is not on the character narrative allowlist."
    assert result["state"]["characters"][char_id] == {"notes": "already tired"}


def test_update_character_persists_narrative_allowlist(live_table):
    char_id = live_table["chars"][0].id
    _seed_state(live_table, {"characters": {char_id: {"notes": "already tired"}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look soaked and set my mind on the gate.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {
                        "character_id": char_id,
                        "fields": {
                            "notes": "soaked to the skin",
                            "goal": "reach the gate",
                            "appearance": "cloak dripping",
                        },
                    },
                }
            ]
        ),
    )

    accepted = _tool_result(result, "update_character")
    assert accepted["ok"] is True
    assert result["state"]["characters"][char_id] == {
        "notes": "soaked to the skin",
        "goal": "reach the gate",
        "appearance": "cloak dripping",
    }


def test_rejected_character_patch_does_not_keep_the_narrative_fields(live_table):
    char_id = live_table["chars"][0].id
    _seed_state(
        live_table,
        {"characters": {char_id: {"notes": "already tired", "hp": 10}}},
    )
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I rewrite the wound and the note together.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {
                        "character_id": char_id,
                        "fields": {"hp": 1, "notes": "should not stick"},
                    },
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "mechanical_field"
    assert result["state"]["characters"][char_id] == {
        "notes": "already tired",
        "hp": 10,
    }
    assert not any(event["type"] == "character_updated" for event in result["events"])


def test_update_character_rejects_non_string_narrative_fields(live_table):
    char_id = live_table["chars"][0].id
    _seed_state(live_table, {"characters": {char_id: {"notes": "already tired"}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I hand over a structured note.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_character",
                    "args": {
                        "character_id": char_id,
                        "fields": {"notes": ["should not stick"], "goal": "reach the gate"},
                    },
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_character")
    assert rejected["ok"] is False
    assert rejected["error"] == "invalid_field"
    assert rejected["message"] == "Field 'notes' must be a string."
    assert result["state"]["characters"][char_id] == {"notes": "already tired"}


def test_update_quest_rejects_an_empty_id_without_writing(live_table):
    _seed_state(live_table, {"quests": {"main": {"progress": 1}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I advance a nameless quest.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_quest",
                    "args": {"quest_id": "  ", "fields": {"progress": 4, "notes": "nope"}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_quest")
    assert rejected["ok"] is False
    assert rejected["error"] == "invalid_quest"
    assert rejected["message"] == "quest_id must be a non-empty string."
    assert result["state"]["quests"] == {"main": {"progress": 1}}
    assert not any(event["type"] == "quest_updated" for event in result["events"])


def test_update_quest_rejects_unknown_fields_without_a_partial_write(live_table):
    _seed_state(live_table, {"quests": {"main": {"progress": 1, "notes": "tide"}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I attach a reward to the quest.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_quest",
                    "args": {
                        "quest_id": "main",
                        "fields": {"progress": 4, "reward": "a gold coin"},
                    },
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_quest")
    assert rejected["ok"] is False
    assert rejected["error"] == "unknown_field"
    assert rejected["message"] == "Field 'reward' is not an allowed quest field."
    assert result["state"]["quests"] == {"main": {"progress": 1, "notes": "tide"}}
    assert not any(event["type"] == "quest_updated" for event in result["events"])


def test_update_quest_persists_structural_fields_for_any_id(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The sluice job stalls.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_quest",
                    "args": {
                        "quest_id": "sluice-run",
                        "fields": {
                            "progress": 2,
                            "notes": "the gate is shut",
                            "status": "stalled",
                        },
                    },
                }
            ]
        ),
    )

    accepted = _tool_result(result, "update_quest")
    assert accepted["ok"] is True
    assert result["state"]["quests"]["sluice-run"] == {
        "progress": 2,
        "notes": "the gate is shut",
        "status": "stalled",
    }


def test_update_quest_rejects_a_non_structural_progress_value(live_table):
    _seed_state(live_table, {"quests": {}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I file the quest as a blob.",
        llm=_PatchLLM(
            [
                {
                    "name": "update_quest",
                    "args": {
                        "quest_id": "sluice-run",
                        "fields": {"progress": {"ticks": 2}, "notes": "should not stick"},
                    },
                }
            ]
        ),
    )

    rejected = _tool_result(result, "update_quest")
    assert rejected["ok"] is False
    assert rejected["error"] == "invalid_field"
    assert rejected["message"] == "Field 'progress' must be a number or string."
    assert result["state"]["quests"] == {}


def test_create_event_rejects_an_unknown_type(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I invent an event type.",
        llm=_PatchLLM(
            [
                {
                    "name": "create_event",
                    "args": {"type": "smuggle", "payload": {"text": "not a real beat"}},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "create_event")
    assert rejected["ok"] is False
    assert rejected["error"] == "unknown_event_type"
    assert rejected["message"] == "Event type 'smuggle' is not allowed."
    assert not any(event["type"] == "smuggle" for event in result["events"])


def test_create_event_persists_an_allowlisted_type(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I knock on the gate.",
        llm=_PatchLLM(
            [
                {
                    "name": "create_event",
                    "args": {"type": "player_action", "payload": {"text": "knock on the gate"}},
                }
            ]
        ),
    )

    accepted = _tool_result(result, "create_event")
    assert accepted["ok"] is True
    assert accepted["result"] == {
        "type": "player_action",
        "payload": {"text": "knock on the gate"},
    }
    assert any(
        event["type"] == "player_action"
        and event["payload"] == {"text": "knock on the gate"}
        for event in result["events"]
    )


def test_write_memory_rejects_blank_content(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I try to remember nothing.",
        llm=_PatchLLM(
            [
                {
                    "name": "write_memory",
                    "args": {"scope": "session", "content": "   "},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "write_memory")
    assert rejected["ok"] is False
    assert rejected["error"] == "empty_content"
    assert rejected["message"] == "Memory content must not be empty."
    assert _memories(live_table) == []
    assert not any(event["type"] == "memory_written" for event in result["events"])


def test_write_memory_rejects_content_over_the_configured_cap(live_table, monkeypatch):
    monkeypatch.setenv("MEMORY_MAX_CHARS", "32")
    too_long = "a" * 33
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I try to remember a long speech.",
        llm=_PatchLLM(
            [
                {
                    "name": "write_memory",
                    "args": {"scope": "campaign", "content": too_long},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "write_memory")
    assert rejected["ok"] is False
    assert rejected["error"] == "content_too_long"
    assert rejected["message"] == "Memory content exceeds 32 characters."
    assert _memories(live_table) == []


def test_write_memory_persists_content_at_the_configured_cap(live_table, monkeypatch):
    monkeypatch.setenv("MEMORY_MAX_CHARS", "32")
    content = "b" * 32
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I remember a short fact.",
        llm=_PatchLLM(
            [
                {
                    "name": "write_memory",
                    "args": {"scope": "session", "content": content},
                }
            ]
        ),
    )

    accepted = _tool_result(result, "write_memory")
    assert accepted["ok"] is True
    stored = _memories(live_table)
    assert [item["content"] for item in stored] == [content]
    assert stored[0]["scope"] == "session"


def test_write_memory_still_rejects_an_unknown_scope(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I try to write a public note.",
        llm=_PatchLLM(
            [
                {
                    "name": "write_memory",
                    "args": {"scope": "table", "content": "everyone heard this"},
                }
            ]
        ),
    )

    rejected = _tool_result(result, "write_memory")
    assert rejected["ok"] is False
    assert rejected["error"] == "invalid"
    assert rejected["message"] == (
        "scope must be one of ('session', 'campaign', 'character_private')"
    )
    assert _memories(live_table) == []


def test_apply_harm_still_changes_hit_points(live_table):
    char_id = live_table["chars"][0].id
    _seed_state(live_table, {"characters": {char_id: {"hp": 10, "max_hp": 10}}})
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The bandit scratches me.",
        llm=_PatchLLM(
            [
                {
                    "name": "begin_combat",
                    "args": {
                        "reason": "Ambush",
                        "npcs": [
                            {
                                "name": "Bandit",
                                "side": "opposition",
                                "hp": 8,
                                "max_hp": 8,
                            }
                        ],
                    },
                },
                {
                    "name": "apply_harm",
                    "args": {"combatant_id": char_id, "amount": 3, "summary": "scratch"},
                },
            ]
        ),
    )

    harm = _tool_result(result, "apply_harm")
    assert harm["ok"] is True
    assert result["state"]["characters"][char_id]["hp"] == 7
    assert result["state"]["characters"][char_id]["max_hp"] == 10
