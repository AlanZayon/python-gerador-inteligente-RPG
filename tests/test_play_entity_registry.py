"""Play turn: Entity Registry gates update_world_state."""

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
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)

BLUEPRINT = {
    "title": "Salt",
    "premise": "Storms gather.",
    "npcs": [{"name": "Dock Master"}],
    "locations": [{"name": "Harbor Watch"}, {"name": "Wharf"}],
    "factions": [{"name": "Harbor Guild"}],
    "fronts": [{"name": "Rising Tide"}],
    "mysteries": [{"question": "Who opened the sluice?"}],
}


class _WorldPatchLLM(MockGMLLM):
    """Mock GM that proposes one update_world_state patch."""

    def __init__(self, patch: dict):
        self._patch = patch

    def complete_turn(self, context: dict) -> LLMTurn:
        return LLMTurn(
            tool_calls=[
                {
                    "name": "update_world_state",
                    "args": {"patch": self._patch},
                }
            ],
            narration="The table waits on the world.",
        )


@pytest.fixture
def live_table(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr("services.play.sessions.SessionLocal", Session)
    monkeypatch.setattr("services.play.gm.runtime.SessionLocal", Session)
    monkeypatch.setattr("services.play.gm.actions.SessionLocal", Session)
    monkeypatch.setattr("services.play.gm.opening.SessionLocal", Session)
    monkeypatch.setattr(
        "services.play.gm.runtime.retrieve_gm_rules",
        lambda **kwargs: [],
    )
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

    job = Job(
        id="job-registry",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(BLUEPRINT),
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
        blueprint_json=job.blueprint_json,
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
    db.refresh(campaign)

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
        "campaign": campaign,
        "chars": chars,
        "session_id": gs.id,
    }
    db.close()
    yield payload


def _seed_world(live_table, world: dict) -> None:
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


def test_unknown_location_patch_is_rejected_and_campaign_state_stays(live_table):
    _seed_world(
        live_table,
        {
            "scene": "At the docks",
            "location": "Harbor Watch",
            "npc_flags": {"Dock Master": "calm"},
            "clocks": {"storm": 1},
            "notes": ["already noted"],
        },
    )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I invent a pier that was never planned.",
        llm=_WorldPatchLLM(
            {
                "location": "Phantom Pier",
                "scene": "should not stick",
                "notes": ["smuggled fact"],
                "npc_flags": {"Ghost Captain": "hostile"},
                "clocks": {"storm": 9},
            }
        ),
    )

    world = next(t for t in result["tool_results"] if t["name"] == "update_world_state")
    assert world["result"]["ok"] is False
    assert world["result"]["error"] == "unknown_entity"
    assert (
        world["result"]["message"]
        == "Unknown entity 'Phantom Pier' is not in the Entity Registry."
    )
    state = result["state"]
    assert state["location"] == "Harbor Watch"
    assert state["scene"] == "At the docks"
    assert state["npc_flags"] == {"Dock Master": "calm"}
    assert state["clocks"] == {"storm": 1}
    assert state["notes"] == ["already noted"]
    assert not any(e["type"] == "world_updated" for e in result["events"])


def _set_blueprint(live_table, blueprint: dict) -> None:
    db = live_table["Session"]()
    campaign = db.query(Campaign).filter(Campaign.id == live_table["campaign"].id).one()
    campaign.blueprint_json = json.dumps(blueprint)
    db.commit()
    db.close()


def _world_result(result):
    return next(t for t in result["tool_results"] if t["name"] == "update_world_state")


def test_normalized_planned_entity_patch_persists(live_table):
    _seed_world(
        live_table,
        {
            "scene": "At the docks",
            "location": "Wharf",
            "npc_flags": {},
            "clocks": {},
            "notes": ["already noted"],
        },
    )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "We move to the planned harbor.",
        llm=_WorldPatchLLM(
            {
                "location": "  harbor   WATCH ",
                "scene": "On the watch",
                "notes": ["tide turns"],
                "npc_flags": {"  dock   MASTER ": "wary"},
                "clocks": {"storm": 2},
            }
        ),
    )

    world = _world_result(result)
    assert world["result"]["ok"] is True
    state = result["state"]
    assert state["location"] == "  harbor   WATCH "
    assert state["scene"] == "On the watch"
    assert state["npc_flags"] == {"  dock   MASTER ": "wary"}
    assert state["clocks"] == {"storm": 2}
    assert state["notes"] == ["already noted", "tide turns"]
    assert any(e["type"] == "world_updated" for e in result["events"])


def test_unknown_npc_flag_rejects_whole_patch(live_table):
    _seed_world(
        live_table,
        {
            "scene": "At the docks",
            "location": "Harbor Watch",
            "npc_flags": {"Dock Master": "calm"},
            "clocks": {"storm": 1},
            "notes": ["already noted"],
        },
    )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "A stranger appears.",
        llm=_WorldPatchLLM(
            {
                "location": "Wharf",
                "scene": "should not stick",
                "notes": ["smuggled fact"],
                "npc_flags": {"Dock Master": "wary", "Ghost Captain": "hostile"},
                "clocks": {"storm": 9},
            }
        ),
    )

    world = _world_result(result)
    assert world["result"]["ok"] is False
    assert world["result"]["error"] == "unknown_entity"
    assert (
        world["result"]["message"]
        == "Unknown entity 'Ghost Captain' is not in the Entity Registry."
    )
    state = result["state"]
    assert state["location"] == "Harbor Watch"
    assert state["scene"] == "At the docks"
    assert state["npc_flags"] == {"Dock Master": "calm"}
    assert state["clocks"] == {"storm": 1}
    assert state["notes"] == ["already noted"]
    assert not any(e["type"] == "world_updated" for e in result["events"])


def test_ambiguous_normalized_name_is_rejected(live_table):
    _set_blueprint(
        live_table,
        {
            **BLUEPRINT,
            "npcs": [{"name": "Dock Master"}],
            "locations": [{"name": "Harbor Watch"}, {"name": "dock   master"}],
        },
    )
    _seed_world(
        live_table,
        {
            "scene": "At the docks",
            "location": "Harbor Watch",
            "npc_flags": {},
            "clocks": {"storm": 1},
            "notes": ["already noted"],
        },
    )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "Which dock master?",
        llm=_WorldPatchLLM(
            {
                "location": "  DOCK   master ",
                "notes": ["picked the wrong one"],
                "npc_flags": {"Dock Master": "angry"},
            }
        ),
    )

    world = _world_result(result)
    assert world["result"]["ok"] is False
    assert world["result"]["error"] == "ambiguous_entity"
    assert (
        world["result"]["message"]
        == "Ambiguous entity '  DOCK   master ' matches more than one Planned Entity."
    )
    state = result["state"]
    assert state["location"] == "Harbor Watch"
    assert state["npc_flags"] == {}
    assert state["notes"] == ["already noted"]
    assert state["clocks"] == {"storm": 1}


def test_duplicate_planned_name_is_ambiguous(live_table):
    _set_blueprint(
        live_table,
        {
            **BLUEPRINT,
            "npcs": [{"name": "Dock Master"}, {"name": "Dock Master"}],
        },
    )
    _seed_world(live_table, {"location": "Wharf", "npc_flags": {}, "notes": ["already noted"]})

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "Two dock masters share a name.",
        llm=_WorldPatchLLM({"npc_flags": {"Dock Master": "which"}, "notes": ["nope"]}),
    )

    world = _world_result(result)
    assert world["result"]["ok"] is False
    assert world["result"]["error"] == "ambiguous_entity"
    assert result["state"]["npc_flags"] == {}
    assert result["state"]["notes"] == ["already noted"]
    assert result["state"]["location"] == "Wharf"


def test_faction_front_and_mystery_are_planned_entities(live_table):
    _seed_world(live_table, {"location": "Wharf", "npc_flags": {}, "notes": []})

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The guild, the front, and the question move.",
        llm=_WorldPatchLLM(
            {
                "location": "  harbor   GUILD ",
                "npc_flags": {
                    "RISING tide": "advancing",
                    "  Who   Opened the   Sluice? ": "open",
                },
            }
        ),
    )

    world = _world_result(result)
    assert world["result"]["ok"] is True
    state = result["state"]
    assert state["location"] == "  harbor   GUILD "
    assert state["npc_flags"] == {
        "RISING tide": "advancing",
        "  Who   Opened the   Sluice? ": "open",
    }


def test_near_miss_and_scene_location_are_not_planned_entities(live_table):
    _set_blueprint(
        live_table,
        {
            **BLUEPRINT,
            "grounded_terms": ["Valdris"],
            "sessions": [
                {
                    "number": 1,
                    "title": "Broken Seal",
                    "scenes": [{"name": "The Dockyard", "location": "South pier"}],
                }
            ],
        },
    )
    _seed_world(live_table, {"location": "Wharf", "notes": ["already noted"], "npc_flags": {}})

    near = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "Almost the harbor.",
        llm=_WorldPatchLLM({"location": "HarborWatch", "notes": ["nope"]}),
    )
    assert _world_result(near)["result"]["ok"] is False
    assert _world_result(near)["result"]["error"] == "unknown_entity"
    assert near["state"]["location"] == "Wharf"
    assert near["state"]["notes"] == ["already noted"]

    scene_only = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The manuscript scene is not a location entry.",
        llm=_WorldPatchLLM({"location": "South pier"}),
    )
    assert _world_result(scene_only)["result"]["error"] == "unknown_entity"
    assert scene_only["state"]["location"] == "Wharf"

    term = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "A grounded term is not an entity.",
        llm=_WorldPatchLLM({"npc_flags": {"Valdris": "named"}}),
    )
    assert _world_result(term)["result"]["error"] == "unknown_entity"
    assert term["state"]["npc_flags"] == {}
    assert term["state"]["location"] == "Wharf"


def test_notes_and_clocks_without_entity_refs_still_persist(live_table):
    _seed_world(
        live_table,
        {"location": "Wharf", "scene": "Quiet", "notes": ["already noted"], "clocks": {}},
    )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The weather turns.",
        llm=_WorldPatchLLM(
            {"notes": ["fog rolls in"], "scene": "Fog", "clocks": {"storm": 3}}
        ),
    )

    assert _world_result(result)["result"]["ok"] is True
    state = result["state"]
    assert state["location"] == "Wharf"
    assert state["scene"] == "Fog"
    assert state["notes"] == ["already noted", "fog rolls in"]
    assert state["clocks"] == {"storm": 3}


def test_scene_notes_and_clocks_cannot_smuggle_an_unregistered_name(live_table):
    _set_blueprint(
        live_table,
        {
            **BLUEPRINT,
            "sessions": [
                {
                    "number": 1,
                    "title": "Broken Seal",
                    "scenes": [{"name": "The Dockyard", "location": "South pier"}],
                }
            ],
        },
    )
    smuggles = (
        {"clocks": {"Ghost Captain": 3}},
        {"scene": "Ghost Captain arrives"},
        {"notes": ["Ghost Captain knows the sluice"]},
        {"notes": ["Met HarborWatch tonight"]},
        {"clocks": {"ghost captain": 1}},
    )
    for patch in smuggles:
        _seed_world(
            live_table,
            {"location": "Wharf", "scene": "Quiet", "notes": ["already noted"], "clocks": {}},
        )
        result = submit_player_action(
            live_table["host"].id,
            live_table["session_id"],
            "A name tries to become canonical.",
            llm=_WorldPatchLLM(patch),
        )
        world = _world_result(result)
        assert world["result"]["ok"] is False
        assert world["result"]["error"] == "unknown_entity"
        state = result["state"]
        assert state["location"] == "Wharf"
        assert state["scene"] == "Quiet"
        assert state["notes"] == ["already noted"]
        assert state["clocks"] == {}
        assert "Ghost Captain" not in json.dumps(state)
        assert "HarborWatch" not in json.dumps(state)
        assert not any(event["type"] == "world_updated" for event in result["events"])

    _seed_world(
        live_table,
        {"location": "Wharf", "scene": "Quiet", "notes": ["already noted"], "clocks": {}},
    )
    allowed = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "The manuscript scene is the beat, and Dock Master is planned.",
        llm=_WorldPatchLLM(
            {
                "scene": "The Dockyard",
                "notes": ["Dock Master watches the tide"],
                "clocks": {"Dock Master": 2},
            }
        ),
    )
    assert _world_result(allowed)["result"]["ok"] is True
    state = allowed["state"]
    assert state["scene"] == "The Dockyard"
    assert state["notes"] == ["already noted", "Dock Master watches the tide"]
    assert state["clocks"] == {"Dock Master": 2}
    assert state["location"] == "Wharf"
