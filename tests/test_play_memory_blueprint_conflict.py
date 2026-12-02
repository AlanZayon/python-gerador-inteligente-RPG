"""write_memory rejects gross Blueprint, Entity Registry, and hard state conflicts."""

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
from services.play.memory import MemoryError, list_memories_for_gm, write_memory
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)

BLUEPRINT = {
    "title": "Salt",
    "npcs": [
        {"name": "Captain Mira", "role": "harbormaster", "attitude": "wary"},
    ],
    "locations": [
        {"name": "Salt Docks", "function": "smuggling pier"},
    ],
    "factions": [{"name": "Dock Guild"}],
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
    monkeypatch.setattr("services.play.gm.runtime.retrieve_gm_rules", lambda **kwargs: [])

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host", email="host@ex.com")
    p2 = User(clerk_id="p2", email="p2@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint_json = json.dumps(BLUEPRINT)
    job = Job(
        id="job-mem-conflict",
        user_id=host.id,
        status="completed",
        blueprint_json=blueprint_json,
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
        blueprint_json=blueprint_json,
        status="ready",
    )
    db.add(campaign)
    db.flush()
    chars = []
    for index, name in enumerate(["Mira", "Joren"]):
        character = CampaignCharacter(
            campaign_id=campaign.id,
            display_name=name,
            sheet_json=json.dumps({"name": name}),
            sort_order=index,
            claimable=True,
        )
        db.add(character)
        chars.append(character)
    db.commit()
    for character in chars:
        db.refresh(character)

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
        "p2": p2,
        "chars": chars,
        "campaign": campaign,
        "session_id": gs.id,
        "blueprint_json": blueprint_json,
    }
    db.close()
    yield payload


def _set_state(live_table, **world) -> None:
    from services.play.gm.state import empty_state

    db = live_table["Session"]()
    gs = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).one()
    state = empty_state()
    state.update(world)
    gs.state_json = json.dumps(state)
    db.commit()
    db.close()


def _memories(live_table) -> list[dict]:
    return list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )


def test_observed_memory_that_denies_a_planned_entity_is_rejected(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="Captain Mira does not exist.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Entity Registry."
    assert _memories(live_table) == []


@pytest.mark.parametrize(
    "content",
    [
        "Dock Guild does not exist.",
        "Salt Docks never existed.",
    ],
)
def test_denying_a_registered_faction_or_location_is_rejected(live_table, content):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content=content,
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Entity Registry."
    assert _memories(live_table) == []


def test_observed_memory_that_negates_a_blueprint_role_is_rejected(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="Captain Mira is not the harbormaster.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Campaign Blueprint."
    assert _memories(live_table) == []


def test_memory_that_agrees_with_a_blueprint_role_is_stored(live_table):
    stored = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="Captain Mira is the harbormaster.",
    )

    assert stored["content"] == "Captain Mira is the harbormaster."
    assert [item["content"] for item in _memories(live_table)] == [
        "Captain Mira is the harbormaster.",
    ]


def test_hypothesis_may_record_a_role_doubt(live_table):
    stored = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="Captain Mira is not the harbormaster.",
        kind="hypothesis",
    )

    assert stored["content"] == "Captain Mira is not the harbormaster."
    assert [item["content"] for item in _memories(live_table)] == [
        "Captain Mira is not the harbormaster.",
    ]


def test_secret_memory_that_negates_a_blueprint_role_is_rejected(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="character_private",
            character_id=live_table["chars"][0].id,
            content="Captain Mira is not the harbormaster.",
            kind="secret",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Campaign Blueprint."
    assert _memories(live_table) == []


def test_hypothesis_still_cannot_deny_a_planned_entity(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="There is no Captain Mira.",
            kind="hypothesis",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Entity Registry."
    assert _memories(live_table) == []


def test_observed_memory_that_negates_a_location_function_is_rejected(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="Salt Docks is not the smuggling pier.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Campaign Blueprint."
    assert _memories(live_table) == []


def test_memory_that_denies_the_current_location_is_rejected(live_table):
    _set_state(live_table, location="Salt Docks")

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="The party is not at Salt Docks.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts Campaign State."
    assert _memories(live_table) == []


def test_memory_that_denies_a_quest_status_is_rejected(live_table):
    _set_state(
        live_table,
        quests={"salt-ledger": {"title": "Salt Ledger", "status": "completed"}},
    )

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="Salt Ledger is not completed.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts Campaign State."
    assert _memories(live_table) == []


def test_memory_that_says_a_dead_npc_is_alive_is_rejected(live_table):
    _set_state(live_table, npc_flags={"Captain Mira": "dead"})

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="Captain Mira is alive.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts Campaign State."
    assert _memories(live_table) == []


def test_memory_that_denies_an_npc_flag_value_is_rejected(live_table):
    _set_state(live_table, npc_flags={"Captain Mira": "dead"})

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="Captain Mira is not dead.",
            kind="hypothesis",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts Campaign State."
    assert _memories(live_table) == []


def test_memory_that_denies_active_combat_is_rejected(live_table):
    _set_state(live_table, combat={"status": "active"})

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="There is no combat.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts Campaign State."
    assert _memories(live_table) == []


def test_absence_of_combat_is_stored_when_no_encounter_is_active(live_table):
    stored = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content="There is no combat.",
    )

    assert stored["content"] == "There is no combat."
    assert [item["content"] for item in _memories(live_table)] == ["There is no combat."]


def test_observed_memory_that_negates_an_npc_attitude_is_rejected(live_table):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="Captain Mira is not wary.",
        )

    assert exc.value.code == "blueprint_conflict"
    assert exc.value.message == "Memory contradicts the Campaign Blueprint."
    assert _memories(live_table) == []


def test_unregistered_name_is_remembered_without_changing_the_blueprint(live_table):
    stored = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="Valdris does not exist.",
    )

    assert stored["content"] == "Valdris does not exist."
    assert [item["content"] for item in _memories(live_table)] == [
        "Valdris does not exist.",
    ]
    db = live_table["Session"]()
    try:
        campaign = db.query(Campaign).filter(Campaign.id == live_table["campaign"].id).one()
        assert campaign.blueprint_json == live_table["blueprint_json"]
    finally:
        db.close()


def test_tool_write_rejects_a_registry_conflict_without_a_row_or_retcon(live_table):
    class ConflictLLM(MockGMLLM):
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "campaign",
                            "content": "Captain Mira does not exist.",
                        },
                    }
                ],
                narration="The harbor stays as it was.",
            )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I declare that Captain Mira was never real.",
        llm=ConflictLLM(),
    )

    rejected = next(
        item["result"]
        for item in result["tool_results"]
        if item["name"] == "write_memory"
    )
    assert rejected["ok"] is False
    assert rejected["error"] == "blueprint_conflict"
    assert rejected["message"] == "Memory contradicts the Entity Registry."
    assert _memories(live_table) == []
    assert not any(event["type"] == "memory_written" for event in result["events"])
    assert not any("retcon" in event["type"] for event in result["events"])


def test_tool_hypothesis_may_record_a_role_doubt(live_table):
    class DoubtLLM(MockGMLLM):
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "campaign",
                            "kind": "hypothesis",
                            "content": "Captain Mira is not the harbormaster.",
                        },
                    }
                ],
                narration="You file the doubt.",
            )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I wonder if the harbormaster title is a cover.",
        llm=DoubtLLM(),
    )

    accepted = next(
        item["result"]
        for item in result["tool_results"]
        if item["name"] == "write_memory"
    )
    assert accepted["ok"] is True
    assert accepted["result"]["content"] == "Captain Mira is not the harbormaster."
    assert [item["content"] for item in _memories(live_table)] == [
        "Captain Mira is not the harbormaster.",
    ]
