"""DC origin stays honest on Roll Call, and GM turns expose safe metadata.

Seam: submit_player_action with MockGMLLM.
Catches a soft-filled DC labeled as book/RAG, a pending Roll Call that drops
dc_source, and turn metadata that dumps the Blueprint Brief or private text.
Misses the future Roll Call UI.
"""

from __future__ import annotations

import logging
import re

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, GameSession, Job, User
from services.play.gm import confirm_roll, submit_player_action
from services.play.gm.mock_llm import LLMTurn, MockGMLLM
from services.play.gm.state import dump_state, load_state
from services.play.memory import write_memory
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
)


def _arm_caplog(caplog):
    """Alembic fileConfig disables loggers created at collection time."""
    logging.disable(logging.NOTSET)
    root = logging.getLogger()
    root.disabled = False
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            logger.disabled = False
    caplog.set_level(logging.INFO)


def _book_retrieve(**kwargs):
    return [
        {
            "text": "A climb uses Strength (Athletics). The book does not set this DC.",
            "page": 182,
            "score": 0.91,
        }
    ]


class _RollLLM(MockGMLLM):
    def __init__(self, roll_args: dict):
        self.roll_args = roll_args

    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "athletics climb"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        args = {
            "character_id": context.get("actor_character_id"),
            "skill": "Athletics",
            "notation": "1d20",
            "reason": "climb the wall",
            **self.roll_args,
        }
        return LLMTurn(
            tool_calls=[{"name": "request_roll", "args": args}],
            narration="",
        )

    def narrate_after_tools(self, context, tool_results):
        return "Mira, make an Athletics check."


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
    monkeypatch.setattr("services.play.gm.runtime.retrieve_gm_rules", lambda **kwargs: [])
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "mock")

    import services.play.gm.actions as actions_mod

    actions_mod._locks.clear()
    actions_mod._queues.clear()

    db = Session()
    host = User(clerk_id="host-dc", email="host-dc@ex.com")
    p2 = User(clerk_id="p2-dc", email="p2-dc@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint = {"title": "Salt", "premise": "Storms gather."}
    job = Job(
        id="job-dc-obs",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(blueprint),
        book_id="bk_dc",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_dc",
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

    payload = {
        "Session": Session,
        "host": host,
        "campaign": campaign,
        "chars": chars,
        "session_id": game.id,
    }
    db.close()
    yield payload


class _QuietLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(tool_calls=[], narration="The tide holds.")


class _CaptureQuietLLM(MockGMLLM):
    def __init__(self):
        self.context = None

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(tool_calls=[], narration="The tide holds.")


def _set_preset(live_table, preset: str) -> None:
    Session = live_table["Session"]
    db = Session()
    job = db.query(Job).filter(Job.id == "job-dc-obs").one()
    job.system_preset = preset
    db.commit()
    db.close()


def _seed_state(live_table, patch: dict) -> None:
    Session = live_table["Session"]
    db = Session()
    game = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).one()
    state = load_state(game.state_json)
    state.update(patch)
    game.state_json = dump_state(state)
    db.commit()
    db.close()


def _replace_blueprint(live_table, blueprint: dict) -> None:
    Session = live_table["Session"]
    db = Session()
    campaign = db.query(Campaign).filter(Campaign.id == live_table["campaign"].id).one()
    campaign.blueprint_json = json.dumps(blueprint)
    db.commit()
    db.close()


def _pending_dc(result: dict) -> dict:
    pending = result["state"]["pending_check"]
    assert isinstance(pending, dict)
    rolled = next(event for event in result["events"] if event["type"] == "roll_requested")
    assert rolled["payload"]["dc_source"] == pending["dc_source"]
    assert rolled["payload"]["dc"] == pending["dc"]
    return pending


def test_soft_filled_dc_stays_preset_scale_after_a_rules_lookup(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_RollLLM({}),
        retrieve_fn=_book_retrieve,
        speak=False,
    )
    pending = _pending_dc(result)
    assert pending["dc"] == 15
    assert pending["dc_source"] == "preset_scale"
    assert pending["rag_hit"] is True


def test_model_dc_stays_model_after_a_rules_lookup(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_RollLLM({"dc": 18}),
        retrieve_fn=_book_retrieve,
        speak=False,
    )
    pending = _pending_dc(result)
    assert pending["dc"] == 18
    assert pending["dc_source"] == "model"


def test_omitted_dc_on_a_generic_preset_stays_omitted(live_table):
    _set_preset(live_table, "generic")
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_RollLLM({}),
        retrieve_fn=_book_retrieve,
        speak=False,
    )
    pending = _pending_dc(result)
    assert pending["dc"] is None
    assert pending["dc_source"] == "omitted"


class _AlternativeDcLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[
                {
                    "name": "request_roll",
                    "args": {
                        "character_id": context.get("actor_character_id"),
                        "skill": "Athletics",
                        "notation": "1d20",
                        "reason": "cross the yard",
                        "alternatives": [
                            {"skill": "Athletics"},
                            {"skill": "Stealth", "dc": 18},
                        ],
                    },
                }
            ],
            narration="Mira can climb or slip past.",
        )


def test_chosen_alternative_that_changes_dc_updates_dc_source(live_table):
    called = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I cross the yard.",
        llm=_AlternativeDcLLM(),
        speak=False,
    )
    pending = _pending_dc(called)
    assert pending["dc"] == 15
    assert pending["dc_source"] == "preset_scale"
    stealth = next(alt for alt in pending["alternatives"] if alt["skill"] == "Stealth")
    assert stealth["dc"] == 18
    assert stealth["dc_source"] == "model"

    resolved = confirm_roll(
        live_table["host"].id,
        live_table["session_id"],
        pending_id=pending["id"],
        chosen_skill="Stealth",
        llm=_QuietLLM(),
        dice_rng=lambda sides: 10,
        speak=False,
    )
    dice = resolved["state"]["last_dice"]
    assert dice["skill"] == "Stealth"
    assert dice["dc"] == 18
    assert dice["dc_source"] == "model"
    rolled = next(event for event in resolved["events"] if event["type"] == "check_result")
    assert rolled["payload"]["dc"] == 18
    assert rolled["payload"]["dc_source"] == "model"


def test_initiative_roll_call_keeps_initiative_dc_source(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I roll initiative.",
        llm=_RollLLM({"skill": "Initiative", "dc": 15, "reason": "roll initiative"}),
        retrieve_fn=_book_retrieve,
        speak=False,
    )
    pending = _pending_dc(result)
    assert pending["dc"] is None
    assert pending["dc_source"] == "initiative"


def test_turn_records_brief_version_hash_and_size(live_table, caplog):
    _arm_caplog(caplog)
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline.",
        llm=MockGMLLM(),
        speak=False,
    )
    obs = result["observability"]
    assert obs["brief_version"] == "1"
    assert re.fullmatch(r"[0-9a-f]{64}", obs["brief_sha256"])
    assert obs["brief_chars"] > 0
    assert 0 < obs["brief_token_estimate"] <= obs["brief_chars"]

    event_obs = next(
        event["payload"]["observability"]
        for event in result["events"]
        if event["type"] == "gm_narration"
    )
    assert event_obs["brief_version"] == "1"
    assert event_obs["brief_sha256"] == obs["brief_sha256"]
    assert event_obs["brief_chars"] == obs["brief_chars"]
    assert event_obs["brief_token_estimate"] == obs["brief_token_estimate"]
    assert "brief_version=1" in caplog.text
    assert f"brief_sha256={obs['brief_sha256']}" in caplog.text
    assert f"brief_chars={obs['brief_chars']}" in caplog.text


def test_brief_hash_is_stable_for_the_same_plan_and_changes_with_it(live_table):
    first = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline.",
        llm=_QuietLLM(),
        speak=False,
    )
    second = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline again.",
        llm=_QuietLLM(),
        speak=False,
    )
    assert second["observability"]["brief_sha256"] == first["observability"]["brief_sha256"]
    assert second["observability"]["brief_chars"] == first["observability"]["brief_chars"]
    assert first["observability"]["tool_validation"] == {
        "accepted": 0,
        "rejected": 0,
        "outcomes": [],
    }

    _replace_blueprint(
        live_table,
        {
            "title": "Salt and a much longer winter ledger of the flats",
            "premise": "Storms gather.",
        },
    )
    third = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline once more.",
        llm=_QuietLLM(),
        speak=False,
    )
    assert third["observability"]["brief_sha256"] != first["observability"]["brief_sha256"]
    assert third["observability"]["brief_chars"] > first["observability"]["brief_chars"]


class _LocationPatchLLM(MockGMLLM):
    def __init__(self, location: str):
        self.location = location

    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[
                {
                    "name": "update_world_state",
                    "args": {
                        "patch": {"location": self.location, "scene": self.location},
                    },
                }
            ],
            narration="The party moves.",
        )


def test_turn_aggregates_tool_validation_without_payloads(live_table, caplog):
    _arm_caplog(caplog)
    _replace_blueprint(
        live_table,
        {
            "title": "Salt",
            "premise": "Storms gather.",
            "locations": [{"name": "Harbor Watch"}],
        },
    )
    accepted = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I head to the watch.",
        llm=_LocationPatchLLM("Harbor Watch"),
        speak=False,
    )
    accepted_validation = accepted["observability"]["tool_validation"]
    assert accepted_validation == {
        "accepted": 1,
        "rejected": 0,
        "outcomes": [{"tool": "update_world_state", "outcome": "accepted"}],
    }
    assert "Harbor Watch" not in json.dumps(accepted_validation)

    caplog.clear()
    rejected = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I invent a pier.",
        llm=_LocationPatchLLM("Nowhere Dock"),
        speak=False,
    )
    rejected_validation = rejected["observability"]["tool_validation"]
    assert rejected_validation == {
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
    assert "Nowhere Dock" not in json.dumps(rejected_validation)
    event_obs = next(
        event["payload"]["observability"]
        for event in rejected["events"]
        if event["type"] == "gm_narration"
    )
    assert event_obs["tool_validation"] == rejected_validation
    assert "tool_validation=accepted=0 rejected=1 update_world_state:rejected:unknown_entity" in caplog.text


def test_turn_log_omits_brief_secrets_sheets_and_private_memories(live_table, caplog):
    premise = "PREMISE-BODY-NOT-FOR-LOGS storms gather over the flats."
    gm_secret = "GMSECRET-VELUM-TOKEN"
    npc_secret = "NPCSECRET-DOCK-KEY"
    sheet_mark = "SHEET-PRIVATE-EXCERPT-77"
    memory_mark = "MEMORY-PRIVATE-ONLY-MIRA"
    _replace_blueprint(
        live_table,
        {
            "title": "Salt",
            "premise": premise,
            "secrets_gm": [gm_secret],
            "npcs": [
                {
                    "name": "Harbormaster Voss",
                    "role": "dock official",
                    "secret": npc_secret,
                }
            ],
            "locations": [{"name": "Harbor Watch"}],
            "sessions": [
                {
                    "number": 1,
                    "title": "Broken Seal",
                    "scenes": [
                        {
                            "name": "Night watch",
                            "location": "Harbor Watch",
                            "purpose": "Hold the dock",
                            "npcs": ["Harbormaster Voss"],
                        }
                    ],
                }
            ],
        },
    )
    _seed_state(live_table, {"scene": "Night watch", "location": "Harbor Watch"})
    Session = live_table["Session"]
    db = Session()
    character = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.id == live_table["chars"][0].id)
        .one()
    )
    character.sheet_json = json.dumps(
        {"name": "Mira", "class": "Rogue", "raw_excerpt": sheet_mark}
    )
    db.commit()
    db.close()
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        character_id=live_table["chars"][0].id,
        content=memory_mark,
    )

    _arm_caplog(caplog)
    llm = _CaptureQuietLLM()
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
    for secret in (premise, gm_secret, npc_secret, sheet_mark, memory_mark):
        assert secret in loaded

    narration_event = next(
        event for event in result["events"] if event["type"] == "gm_narration"
    )
    published = json.dumps(
        {
            "observability": result["observability"],
            "narration_event": narration_event["payload"],
        }
    )
    for secret in (premise, gm_secret, npc_secret, sheet_mark, memory_mark):
        assert secret not in published
        assert secret not in caplog.text
    assert "brief_sha256=" in caplog.text
    assert "gm_turn" in caplog.text
    assert "blueprint_brief" not in result["observability"]
    assert "gm_private" not in published
