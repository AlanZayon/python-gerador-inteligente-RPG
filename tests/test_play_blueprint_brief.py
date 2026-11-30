"""Blueprint Brief is the canonical play context on every GM turn."""

from __future__ import annotations

import base64
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, GameSession, Job, User
from services.play.gm import MockGMLLM, submit_player_action
from services.play.gm.mock_llm import LLMTurn
from services.voice import MockTextToSpeech
from services.play.sessions import (
    claim_character,
    create_game_session,
    join_game_session,
    set_ready,
    start_game_session,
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
    host = User(clerk_id="host-brief", email="host-brief@ex.com")
    p2 = User(clerk_id="p2-brief", email="p2-brief@ex.com")
    db.add_all([host, p2])
    db.commit()
    for u in (host, p2):
        db.refresh(u)

    job = Job(
        id="job-brief",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps({"title": "Salt", "premise": "Storms gather."}),
        book_id="bk_brief",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="bk_brief",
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
        "p2": p2,
        "campaign": campaign,
        "chars": chars,
        "session_id": gs.id,
    }
    db.close()
    yield payload


def _load_table(live_table, blueprint: dict, state_patch: dict | None = None):
    Session = live_table["Session"]
    db = Session()
    campaign = db.query(Campaign).filter(Campaign.id == live_table["campaign"].id).first()
    campaign.blueprint_json = json.dumps(blueprint)
    if state_patch is not None:
        gs = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).first()
        state = json.loads(gs.state_json or "{}")
        state.update(state_patch)
        gs.state_json = json.dumps(state)
    db.commit()
    db.close()


class _CaptureLLM(MockGMLLM):
    def __init__(self):
        self.contexts: list[dict] = []

    def complete_turn(self, context):
        self.contexts.append(context)
        return LLMTurn(tool_calls=[], narration="The tide holds.")


def test_gm_turn_context_includes_blueprint_brief_for_the_campaign(live_table):
    _load_table(
        live_table,
        {
            "title": "Salt on the Throne",
            "premise": "Storms gather over the salt flats and old debts come due.",
            "tone": "gritty",
        },
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the waterline.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["campaign"]["title"] == "Salt on the Throne"
    assert brief["campaign"]["premise"] == (
        "Storms gather over the salt flats and old debts come due."
    )
    assert brief["campaign"]["tone"] == "gritty"


DOCKYARD_BLUEPRINT = {
    "title": "Salt on the Throne",
    "premise": "Storms gather over the salt flats and old debts come due.",
    "tone": "gritty",
    "stakes": "Whoever controls the flats controls the winter grain.",
    "npcs": [
        {
            "name": "Inland Miller Bram",
            "role": "grain broker",
            "want": "hoard winter grain inland",
            "secret": "MILL-SECRET-99",
        },
        {
            "name": "Harbormaster Voss",
            "role": "dock official",
            "want": "find the broken seal",
            "secret": "VELUM-9-VOSS",
        },
    ],
    "locations": [
        {"name": "Inland mill", "function": "grain store", "senses": "flour dust"},
        {"name": "South pier", "function": "customs dock", "senses": "tar and gulls"},
    ],
    "factions": [
        {"name": "Crown Tax", "want": "seize the flats"},
        {"name": "Salt Guild", "want": "own the docks"},
    ],
    "fronts": [
        {"name": "Inland Blight", "impulse": "spoil the grain", "doom": "famine inland"},
        {"name": "Rising Toll", "impulse": "choke the harbor", "doom": "docks close"},
    ],
    "sessions": [
        {
            "number": 1,
            "title": "Broken Seal",
            "objectives": ["Find who broke the seal", "Watch the Rising Toll"],
            "scenes": [
                {
                    "name": "The Dockyard",
                    "location": "South pier",
                    "purpose": "Discover the broken seal while the Salt Guild watches",
                    "npcs": ["Harbormaster Voss"],
                }
            ],
            "choices": [{"decision": "Trust Voss or the Salt Guild?"}],
        },
        {
            "number": 2,
            "title": "Quiet Mill",
            "objectives": ["Learn why the mill stopped"],
            "scenes": [
                {
                    "name": "The Wheelhouse",
                    "location": "Inland mill",
                    "purpose": "Confront the grain hoard",
                    "npcs": ["Inland Miller Bram"],
                }
            ],
        },
    ],
    "secrets_gm": ["The priest opened the first sluice. Passphrase VELUM-9."],
}


def test_gm_turn_brief_keeps_scene_entities_and_omits_other_session(live_table):
    _load_table(
        live_table,
        DOCKYARD_BLUEPRINT,
        {"scene": "The Dockyard", "location": "South pier"},
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I inspect the customs stamp.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["linkage"] == "scene"
    assert brief["current_session"]["number"] == 1
    assert brief["current_session"]["title"] == "Broken Seal"
    assert brief["current_scene"] == {
        "name": "The Dockyard",
        "location": "South pier",
        "purpose": "Discover the broken seal while the Salt Guild watches",
    }
    assert [npc["name"] for npc in brief["relevant_entities"]["npcs"]] == [
        "Harbormaster Voss"
    ]
    assert brief["relevant_entities"]["npcs"][0]["role"] == "dock official"
    assert brief["relevant_entities"]["npcs"][0]["want"] == "find the broken seal"
    assert "secret" not in brief["relevant_entities"]["npcs"][0]
    assert [loc["name"] for loc in brief["relevant_entities"]["locations"]] == ["South pier"]
    assert [fac["name"] for fac in brief["relevant_entities"]["factions"]] == ["Salt Guild"]
    assert [front["name"] for front in brief["active_story_elements"]["fronts"]] == [
        "Rising Toll"
    ]
    public = {k: v for k, v in brief.items() if k != "gm_private"}
    public_text = json.dumps(public)
    assert "Inland Miller Bram" not in public_text
    assert "hoard winter grain inland" not in public_text
    assert "Inland mill" not in public_text
    assert "Inland Blight" not in public_text
    assert "flour dust" not in public_text


def test_weak_scene_linkage_stays_a_thin_summary(live_table):
    _load_table(
        live_table,
        DOCKYARD_BLUEPRINT,
        {"scene": "An unmarked bend", "location": "Foggy crossroads"},
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I wait where the roads fade.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["linkage"] == "thin"
    assert brief["current_scene"] is None
    assert brief["current_session"] is None
    assert brief["relevant_entities"]["npcs"] == []
    assert brief["relevant_entities"]["locations"] == []
    assert brief["relevant_entities"]["factions"] == []
    assert brief["active_story_elements"]["fronts"] == []
    assert brief["campaign"]["title"] == "Salt on the Throne"
    assert "old debts come due" in brief["campaign"]["premise"]
    assert "broken seal" in brief["opening"]["start_hook"].lower()
    linked = json.dumps(
        {
            "current_scene": brief["current_scene"],
            "current_session": brief["current_session"],
            "relevant_entities": brief["relevant_entities"],
            "active_story_elements": brief["active_story_elements"],
        }
    )
    assert "Harbormaster Voss" not in linked
    assert "Inland Miller Bram" not in linked
    assert "South pier" not in linked
    whole = json.dumps(brief)
    assert "Inland Miller Bram" not in whole
    assert "Inland mill" not in whole
    assert "Foggy crossroads" not in whole


def test_weak_name_substring_does_not_import_a_session(live_table):
    """'pier' and 'The Dock' are fragments of planned labels, not that scene."""
    _load_table(
        live_table,
        DOCKYARD_BLUEPRINT,
        {"scene": "The Dock", "location": "pier"},
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I wait on a nameless pier.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["linkage"] == "thin"
    assert brief["current_scene"] is None
    assert brief["current_session"] is None
    assert brief["relevant_entities"]["npcs"] == []
    assert brief["relevant_entities"]["locations"] == []
    assert brief["relevant_entities"]["factions"] == []
    assert brief["active_story_elements"]["fronts"] == []
    linked = json.dumps(
        {
            "relevant_entities": brief["relevant_entities"],
            "active_story_elements": brief["active_story_elements"],
            "current_scene": brief["current_scene"],
            "current_session": brief["current_session"],
        }
    )
    assert "Harbormaster Voss" not in linked
    assert "Salt Guild" not in linked
    assert "Inland Miller Bram" not in linked
    assert "South pier" not in linked
    assert "Inland mill" not in linked


def test_scene_label_inside_a_longer_beat_still_links(live_table):
    _load_table(
        live_table,
        DOCKYARD_BLUEPRINT,
        {"scene": "The Dockyard at dusk", "location": "fog"},
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the pier.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["linkage"] == "scene"
    assert brief["current_scene"]["name"] == "The Dockyard"
    assert [npc["name"] for npc in brief["relevant_entities"]["npcs"]] == [
        "Harbormaster Voss"
    ]
    assert "Inland Miller Bram" not in json.dumps(brief["relevant_entities"])


def test_absent_blueprint_does_not_invent_play_context(live_table):
    _load_table(live_table, {})
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look around.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    assert brief["linkage"] == "absent"
    assert brief["campaign"]["title"] == ""
    assert brief["campaign"]["premise"] == ""
    assert brief["relevant_entities"]["npcs"] == []
    assert brief["current_scene"] is None
    assert "Trouble gathers" not in json.dumps(brief)


def test_brief_orders_scene_npcs_by_name_and_repeats_stably(live_table):
    blueprint = {
        "title": "Salt on the Throne",
        "premise": "Storms gather over the salt flats.",
        "npcs": [
            {"name": "Zara Quill", "role": "scribe", "want": "copy the seal"},
            {"name": "Ada Salt", "role": "porter", "want": "move the crate"},
        ],
        "locations": [{"name": "South pier", "function": "customs dock"}],
        "sessions": [
            {
                "number": 1,
                "title": "Broken Seal",
                "scenes": [
                    {
                        "name": "The Dockyard",
                        "location": "South pier",
                        "purpose": "Open the crate",
                        "npcs": ["Zara Quill", "Ada Salt"],
                    }
                ],
            }
        ],
    }
    _load_table(live_table, blueprint, {"scene": "The Dockyard", "location": "South pier"})
    first = _CaptureLLM()
    second = _CaptureLLM()
    for llm in (first, second):
        submit_player_action(
            live_table["host"].id,
            live_table["session_id"],
            "I read the crate mark.",
            llm=llm,
            speak=False,
        )
    assert [npc["name"] for npc in first.contexts[0]["blueprint_brief"]["relevant_entities"]["npcs"]] == [
        "Ada Salt",
        "Zara Quill",
    ]
    assert json.dumps(first.contexts[0]["blueprint_brief"]) == json.dumps(
        second.contexts[0]["blueprint_brief"]
    )


def test_brief_respects_configured_character_budget(live_table, monkeypatch):
    monkeypatch.setenv("BLUEPRINT_BRIEF_MAX_CHARS", "1200")
    bulk = "BULKMARKER " * 150
    blueprint = {
        "title": "Salt on the Throne",
        "premise": "Storms gather over the salt flats.",
        "npcs": [
            {"name": "Zara Quill", "role": "scribe", "want": bulk},
            {"name": "Ada Salt", "role": "porter", "want": "move the crate"},
        ],
        "locations": [{"name": "South pier", "function": "customs dock"}],
        "sessions": [
            {
                "number": 1,
                "title": "Broken Seal",
                "scenes": [
                    {
                        "name": "The Dockyard",
                        "location": "South pier",
                        "purpose": "Open the crate",
                        "npcs": ["Zara Quill", "Ada Salt"],
                    }
                ],
            }
        ],
    }
    _load_table(live_table, blueprint, {"scene": "The Dockyard", "location": "South pier"})
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I check the seal.",
        llm=llm,
        speak=False,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    encoded = json.dumps(brief, ensure_ascii=False)
    assert len(encoded) <= 1200
    assert brief["campaign"]["title"] == "Salt on the Throne"
    assert [npc["name"] for npc in brief["relevant_entities"]["npcs"]] == [
        "Ada Salt",
        "Zara Quill",
    ]
    assert "BULKMARKER BULKMARKER BULKMARKER BULKMARKER BULKMARKER" not in encoded


class _LeakLLM(MockGMLLM):
    def __init__(self):
        self.contexts: list[dict] = []

    def complete_turn(self, context):
        self.contexts.append(context)
        return LLMTurn(
            tool_calls=[],
            narration="The harbormaster whispers VELUM-9 and VELUM-9-VOSS.",
        )


def test_gm_secret_stays_private_and_out_of_player_and_tts_paths(live_table):
    _load_table(
        live_table,
        DOCKYARD_BLUEPRINT,
        {"scene": "The Dockyard", "location": "South pier"},
    )
    llm = _LeakLLM()
    tts = MockTextToSpeech()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I ask what the seal means.",
        llm=llm,
        tts=tts,
        speak=True,
    )
    brief = llm.contexts[0]["blueprint_brief"]
    public = json.dumps({k: v for k, v in brief.items() if k != "gm_private"})
    private = json.dumps(brief["gm_private"])
    assert "VELUM-9" not in public
    assert "VELUM-9-VOSS" not in public
    assert "Passphrase VELUM-9" in private
    assert "VELUM-9-VOSS" in private
    assert "MILL-SECRET-99" not in json.dumps(brief)
    assert "VELUM-9" not in result["narration"]
    assert "VELUM-9" not in json.dumps(result["events"])
    assert "VELUM-9" not in json.dumps(result["state"])
    assert tts.calls
    assert all("VELUM-9" not in call for call in tts.calls)
    audio = result.get("audio") or {}
    if audio.get("data_base64"):
        raw = base64.b64decode(audio["data_base64"])
        assert b"VELUM-9" not in raw


def test_short_gm_secret_stays_out_of_narration_events_and_tts(live_table):
    blueprint = json.loads(json.dumps(DOCKYARD_BLUEPRINT))
    blueprint["secrets_gm"] = ["KQ7"]
    blueprint["npcs"][1]["secret"] = "PIN"
    _load_table(
        live_table,
        blueprint,
        {"scene": "The Dockyard", "location": "South pier"},
    )
    llm = _ShortSecretLeakLLM()
    tts = MockTextToSpeech()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I ask what the seal means.",
        llm=llm,
        tts=tts,
        speak=True,
    )
    for secret in ("KQ7", "PIN"):
        assert secret not in result["narration"]
        assert secret not in json.dumps(result["events"])
        assert all(secret not in call for call in tts.calls)
        audio = result.get("audio") or {}
        if audio.get("data_base64"):
            raw = base64.b64decode(audio["data_base64"])
            assert secret.encode() not in raw


class _ShortSecretLeakLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[],
            narration="The harbormaster whispers KQ7 and PIN before the tide turns.",
        )


def test_live_turn_folds_opening_into_the_brief(live_table):
    _load_table(
        live_table,
        {
            "title": "Salt on the Throne",
            "premise": "Storms gather over the salt flats and old debts come due.",
            "central_conflict": "Smugglers versus the crown's tax collectors.",
            "tone": "gritty",
            "sessions": [
                {
                    "number": 1,
                    "title": "Broken Seal",
                    "scenes": [
                        {
                            "name": "The Dockyard",
                            "location": "South pier",
                            "purpose": "Discover the broken seal and choose who to trust",
                        }
                    ],
                }
            ],
        },
        {"scene": "The Dockyard", "location": "South pier"},
    )
    llm = _CaptureLLM()
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the pier.",
        llm=llm,
        speak=False,
    )
    context = llm.contexts[0]
    assert "opening_brief" not in context
    brief = context["blueprint_brief"]
    assert "Smugglers versus the crown" in brief["opening"]["overview"]
    assert "old debts come due" in brief["opening"]["overview"]
    assert "broken seal" in brief["opening"]["start_hook"].lower()
    assert brief["current_scene"]["name"] == "The Dockyard"

    from services.play.gm.live_llm import LiveGMLLM

    messages = LiveGMLLM._build_messages(LiveGMLLM.__new__(LiveGMLLM), context)
    user = json.loads(messages[1]["content"])
    assert "opening_brief" not in user
    assert "campaign_overview" not in user
    assert "campaign_start_hook" not in user
    assert "campaign_overview" not in messages[0]["content"]
    assert "campaign_start_hook" not in messages[0]["content"]
    assert user["blueprint_brief"]["opening"]["overview"] == brief["opening"]["overview"]
    assert user["blueprint_brief"]["opening"]["start_hook"] == brief["opening"]["start_hook"]
    assert "blueprint_title" in user
    assert user["blueprint_title"] == "Salt on the Throne"

    opening_context = {**context, "purpose": "session_opening"}
    opening_messages = LiveGMLLM._build_messages(
        LiveGMLLM.__new__(LiveGMLLM), opening_context
    )
    assert "campaign_overview" not in opening_messages[0]["content"]
    assert "campaign_start_hook" not in opening_messages[0]["content"]
    opening_user = json.loads(opening_messages[1]["content"])
    assert "campaign_overview" not in opening_user
    assert "campaign_start_hook" not in opening_user
    assert opening_user["blueprint_brief"]["opening"]["start_hook"] == brief["opening"]["start_hook"]


class _SilentOpenLLM:
    def complete_turn(self, context):
        self.context = context
        return LLMTurn(tool_calls=[], narration="")


class _LongOpenLLM:
    def __init__(self):
        self.contexts: list[dict] = []

    def complete_turn(self, context):
        self.contexts.append(context)
        text = (
            "The salt wind crosses the empty pier and the table takes its seats. "
            "No one has spoken the first question yet, and the water keeps its own counsel."
        )
        return LLMTurn(tool_calls=[], narration=text)


def test_opening_fallback_does_not_invent_a_hook(live_table):
    _load_table(live_table, {"title": "Echoes"})
    from services.play.gm.opening import deliver_session_opening

    result = deliver_session_opening(live_table["session_id"], llm=_SilentOpenLLM())
    assert "Trouble gathers" not in (result["narration"] or "")
    assert "Echoes" in (result["narration"] or "")
    assert "Trouble gathers" not in json.dumps(result["state"])


def test_mock_opening_does_not_invent_a_hook_when_the_brief_is_empty():
    turn = MockGMLLM().complete_turn(
        {
            "purpose": "session_opening",
            "blueprint": {"title": "Echoes"},
            "blueprint_brief": {
                "linkage": "absent",
                "campaign": {"title": "Echoes", "premise": "", "tone": ""},
                "opening": {"overview": "", "start_hook": ""},
            },
            "party": [],
            "campaign_state": {},
        }
    )
    assert "Trouble gathers" not in turn.narration


def test_session_opening_records_brief_and_tool_validation(live_table):
    import re

    _load_table(
        live_table,
        {
            "title": "Salt on the Throne",
            "premise": "Storms gather over the salt flats.",
            "secrets_gm": ["GMSECRET-OPENING-SHOULD-STAY-OUT"],
        },
    )
    from services.play.gm.opening import deliver_session_opening

    llm = _LongOpenLLM()
    result = deliver_session_opening(live_table["session_id"], llm=llm)
    action = llm.contexts[0]["player_action"]
    assert "campaign_overview" not in action
    assert "campaign_start_hook" not in action
    obs = result["observability"]
    assert obs["purpose"] == "session_opening"
    assert obs["brief_version"] == "1"
    assert re.fullmatch(r"[0-9a-f]{64}", obs["brief_sha256"])
    assert obs["brief_chars"] > 0
    assert 0 < obs["brief_token_estimate"] <= obs["brief_chars"]
    assert obs["tool_validation"] == {"accepted": 0, "rejected": 0, "outcomes": []}
    dumped = json.dumps(obs)
    assert "GMSECRET-OPENING-SHOULD-STAY-OUT" not in dumped
    assert "blueprint_brief" not in dumped
    event = next(item for item in result["events"] if item["type"] == "gm_narration")
    event_obs = event["payload"]["observability"]
    assert event_obs["brief_sha256"] == obs["brief_sha256"]
    assert event_obs["brief_chars"] == obs["brief_chars"]
    assert event_obs["tool_validation"] == obs["tool_validation"]
    assert "GMSECRET-OPENING-SHOULD-STAY-OUT" not in json.dumps(event_obs)
