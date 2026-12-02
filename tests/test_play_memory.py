"""Play Application: session / campaign / character-private memory."""

from __future__ import annotations

import json
import logging

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, Job, Memory, User
from services.play.gm import MockGMLLM, submit_player_action
from services.play.gm.mock_llm import LLMTurn
from services.play.memory import (
    MemoryError,
    filter_memories_for_character,
    filter_public_narration,
    list_memories_for_gm,
    write_memory,
)
from services.play.sessions import (
    claim_character,
    create_game_session,
    end_game_session,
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
    for path in (
        "services.play.sessions.SessionLocal",
        "services.play.gm.runtime.SessionLocal",
        "services.play.gm.actions.SessionLocal",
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
    for u in (host, p2):
        db.refresh(u)

    job = Job(
        id="job-mem",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps({"title": "Salt"}),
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
            sheet_json=json.dumps({"name": name}),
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
    start_game_session(host.id, gs.id)[0]

    payload = {
        "Session": Session,
        "host": host,
        "p2": p2,
        "chars": chars,
        "campaign": campaign,
        "session_id": gs.id,
    }
    db.close()
    yield payload


class MemoryScriptLLM(MockGMLLM):
    """Scripted GM that writes memories on cue, then uses them on later turns."""

    def complete_turn(self, context):
        action = (context.get("player_action") or "").strip()
        lower = action.lower()
        character_id = context.get("actor_character_id")

        if "secret passphrase" in lower or "whisper" in lower:
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "character_private",
                            "character_id": character_id,
                            "content": "The vault passphrase is SILVER-GULL.",
                        },
                    },
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "session",
                            "content": "Party investigated the harbormaster's ledger.",
                        },
                    },
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "campaign",
                            "content": "The Salt conspiracy touches the dock guild.",
                        },
                    },
                ],
                narration="You alone overhear a whispered passphrase.",
            )

        if "what do i remember" in lower:
            mems = context.get("memories_gm") or []
            private = [m for m in mems if m.get("scope") == "character_private"]
            text = private[0]["content"] if private else "nothing private"
            # Deliberately leak into narration — filter must scrub for public broadcast.
            return LLMTurn(
                tool_calls=[],
                narration=f"Publicly you recall: {text}",
            )

        return super().complete_turn(context)


def test_session_and_campaign_memories_persist_across_turns(live_table):
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I whisper to learn the secret passphrase.",
        llm=MemoryScriptLLM(),
    )
    gm_memories = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    scopes = {m["scope"] for m in gm_memories}
    assert "session" in scopes
    assert "campaign" in scopes
    assert "character_private" in scopes

    # Second turn: GM context includes prior memories
    captured = {}

    class Capture(MemoryScriptLLM):
        def complete_turn(self, context):
            captured["memories_gm"] = context.get("memories_gm")
            return LLMTurn(tool_calls=[], narration="Noted.")

    submit_player_action(
        live_table["p2"].id,
        live_table["session_id"],
        "I look around.",
        llm=Capture(),
    )
    assert any(m["scope"] == "session" for m in captured["memories_gm"])
    assert any(m["scope"] == "campaign" for m in captured["memories_gm"])


def test_live_prompt_includes_memories(live_table):
    from services.play.gm.live_llm import LiveGMLLM

    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content="The harbor bell rang twice.",
    )
    captured = {}

    class Capture(MockGMLLM):
        def complete_turn(self, context):
            captured["context"] = context
            llm = LiveGMLLM.__new__(LiveGMLLM)
            messages = LiveGMLLM._build_messages(llm, context)
            captured["user"] = json.loads(messages[1]["content"])
            return LLMTurn(tool_calls=[], narration="You hear the harbor.")

    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I listen.",
        llm=Capture(),
    )
    assert any(
        "harbor bell" in (m.get("content") or "").lower()
        for m in captured["user"].get("memories") or []
    )
    assert "ability_scores" in (captured["user"].get("actor_sheet") or {})


def test_character_private_not_in_other_player_filtered_context(live_table):
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content="The vault passphrase is SILVER-GULL.",
        character_id=mira_id,
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content="We found a torn map.",
    )

    for_mira = filter_memories_for_character(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        character_id=mira_id,
    )
    for_joren = filter_memories_for_character(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        character_id=joren_id,
    )
    mira_texts = " ".join(m["content"] for m in for_mira)
    joren_texts = " ".join(m["content"] for m in for_joren)
    assert "SILVER-GULL" in mira_texts
    assert "SILVER-GULL" not in joren_texts
    assert "torn map" in joren_texts


def test_public_narration_does_not_leak_private_secrets(live_table):
    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I whisper to learn the secret passphrase.",
        llm=MemoryScriptLLM(),
    )
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "What do I remember?",
        llm=MemoryScriptLLM(),
    )
    assert "SILVER-GULL" not in result["narration"]
    # GM still knows privately
    gm = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    assert any("SILVER-GULL" in m["content"] for m in gm)

    # Second Player turn: filtered context must not include Mira's secret
    captured = {}

    class SecondPlayerCapture(MockGMLLM):
        def complete_turn(self, context):
            captured["memories_player"] = context.get("memories_player")
            captured["memories_gm"] = context.get("memories_gm")
            return LLMTurn(tool_calls=[], narration="Joren notices nothing unusual.")

    other = submit_player_action(
        live_table["p2"].id,
        live_table["session_id"],
        "I watch Mira carefully.",
        llm=SecondPlayerCapture(),
    )
    player_texts = " ".join(m["content"] for m in captured["memories_player"])
    assert "SILVER-GULL" not in player_texts
    assert "SILVER-GULL" not in other["narration"]
    assert any("SILVER-GULL" in m["content"] for m in captured["memories_gm"])


def test_write_memory_defaults_kind_to_observed(live_table):
    written = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The dock guild meets at dusk.",
    )

    assert written["kind"] == "observed"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    stored = [m for m in listed if m["content"] == "The dock guild meets at dusk."]
    assert len(stored) == 1
    assert stored[0]["kind"] == "observed"


def test_write_memory_persists_hypothesis_and_secret_kinds(live_table):
    mira_id = live_table["chars"][0].id
    hypothesis = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The guildmaster may be the smuggler.",
        kind="hypothesis",
    )
    secret = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content="The true vault is under the chapel.",
        character_id=mira_id,
        kind="secret",
    )

    assert hypothesis["kind"] == "hypothesis"
    assert secret["kind"] == "secret"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    by_content = {m["content"]: m["kind"] for m in listed}
    assert by_content["The guildmaster may be the smuggler."] == "hypothesis"
    assert by_content["The true vault is under the chapel."] == "secret"


@pytest.mark.parametrize("bad_kind", ["rumor", "Hypothesis", ""])
def test_write_memory_rejects_an_invalid_kind(live_table, bad_kind):
    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="Someone saw a ghost ship.",
            kind=bad_kind,
        )

    assert exc.value.code == "invalid"
    assert exc.value.message == "kind must be one of ('observed', 'hypothesis', 'secret')"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    assert all("ghost ship" not in m["content"] for m in listed)


def test_write_memory_rejects_a_normalized_duplicate_in_the_same_key(live_table):
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The harbor bell rang twice.",
    )

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="campaign",
            content="  the   harbor\nbell rang twice. ",
        )

    assert exc.value.code == "duplicate"
    assert exc.value.message == (
        "A matching memory already exists for this campaign, scope, and owner."
    )
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    matches = [m for m in listed if "harbor bell" in m["content"].casefold()]
    assert len(matches) == 1
    assert matches[0]["content"] == "The harbor bell rang twice."


def test_same_text_in_another_scope_or_character_is_a_separate_memory(live_table):
    text = "A lantern was left on the pier."
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content=text,
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content=text,
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content=text,
        character_id=mira_id,
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content=text,
        character_id=joren_id,
    )

    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    pier = [m for m in listed if m["content"] == text]
    assert len(pier) == 4
    assert {(m["scope"], m["character_id"]) for m in pier} == {
        ("campaign", None),
        ("session", None),
        ("character_private", mira_id),
        ("character_private", joren_id),
    }


def test_same_session_text_in_another_game_session_is_kept(live_table):
    text = "The tide turned at noon."
    first = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content=text,
    )
    end_game_session(live_table["host"].id, live_table["session_id"])
    other = create_game_session(live_table["host"].id, live_table["campaign"].id)
    assert other.id != live_table["session_id"]
    second = write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=other.id,
        scope="session",
        content=text,
    )

    assert first["id"] != second["id"]
    in_first = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    in_second = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=other.id,
    )
    assert [m["id"] for m in in_first if m["content"] == text] == [first["id"]]
    assert [m["id"] for m in in_second if m["content"] == text] == [second["id"]]


def test_campaign_duplicate_is_rejected_from_another_session(live_table):
    text = "The salt tax was abolished."
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content=text,
    )
    end_game_session(live_table["host"].id, live_table["session_id"])
    other = create_game_session(live_table["host"].id, live_table["campaign"].id)
    assert other.id != live_table["session_id"]

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=other.id,
            scope="campaign",
            content=text.upper(),
        )

    assert exc.value.code == "duplicate"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    matches = [m for m in listed if "salt tax" in m["content"].casefold()]
    assert len(matches) == 1
    assert matches[0]["content"] == text


def test_duplicate_text_with_a_different_kind_does_not_create_a_second_row(live_table):
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="session",
        content="The pier lamp is out.",
        kind="observed",
    )

    with pytest.raises(MemoryError) as exc:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="The pier lamp is out.",
            kind="hypothesis",
        )

    assert exc.value.code == "duplicate"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    matches = [m for m in listed if m["content"] == "The pier lamp is out."]
    assert len(matches) == 1
    assert matches[0]["kind"] == "observed"


def test_hypothesis_is_labeled_in_the_memory_brief(live_table):
    from services.sheet_extraction import memories_brief_for_prompt

    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The guildmaster may be the smuggler.",
        kind="hypothesis",
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The dock guild meets at dusk.",
        kind="observed",
    )
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    brief = memories_brief_for_prompt(listed)
    hypothesis = next(row for row in brief if "smuggler" in row["content"])
    observed = next(row for row in brief if "dock guild" in row["content"])

    assert hypothesis["kind"] == "hypothesis"
    assert hypothesis["content"] == "[hypothesis] The guildmaster may be the smuggler."
    assert observed["kind"] == "observed"
    assert observed["content"] == "The dock guild meets at dusk."

    long_hypothesis = memories_brief_for_prompt(
        [
            {
                "scope": "campaign",
                "character_id": None,
                "kind": "hypothesis",
                "content": "Y" * 500,
            }
        ]
    )
    assert long_hypothesis[0]["content"].startswith("[hypothesis] ")
    assert len(long_hypothesis[0]["content"]) == 400


def test_memory_kind_does_not_change_who_can_see_a_memory(live_table):
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="campaign",
        content="The chapel vault is real.",
        kind="secret",
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content="Mira saw the smuggler's mark.",
        character_id=mira_id,
        kind="observed",
    )
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        content="Joren knows the tide chart.",
        character_id=joren_id,
        kind="secret",
    )

    def texts(rows: list[dict]) -> str:
        return " ".join(row["content"] for row in rows)

    mira = texts(
        filter_memories_for_character(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            character_id=mira_id,
        )
    )
    joren = texts(
        filter_memories_for_character(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            character_id=joren_id,
        )
    )
    gm = texts(
        list_memories_for_gm(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
        )
    )

    assert "The chapel vault is real." in mira
    assert "The chapel vault is real." in joren
    assert "The chapel vault is real." in gm
    assert "Mira saw the smuggler's mark." in mira
    assert "Mira saw the smuggler's mark." not in joren
    assert "Mira saw the smuggler's mark." in gm
    assert "Joren knows the tide chart." not in mira
    assert "Joren knows the tide chart." in joren
    assert "Joren knows the tide chart." in gm


def test_gm_tool_write_memory_persists_the_given_kind(live_table):
    class Once(MockGMLLM):
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "campaign",
                            "content": "The bell tower is locked.",
                            "kind": "hypothesis",
                        },
                    }
                ],
                narration="You suspect the tower is locked.",
            )

    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I study the tower.",
        llm=Once(),
    )
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    stored = [m for m in listed if m["content"] == "The bell tower is locked."]
    assert len(stored) == 1
    assert stored[0]["kind"] == "hypothesis"


def test_gm_tool_rejects_an_invalid_memory_kind(live_table):
    class Once(MockGMLLM):
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "session",
                            "content": "Everyone heard a rumor.",
                            "kind": "rumor",
                        },
                    }
                ],
                narration="Nothing sticks.",
            )

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I try to record a rumor.",
        llm=Once(),
    )
    rejected = next(t for t in result["tool_results"] if t["name"] == "write_memory")["result"]
    assert rejected["ok"] is False
    assert rejected["error"] == "invalid"
    listed = list_memories_for_gm(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
    )
    assert all("rumor" not in m["content"].casefold() for m in listed)
    assert not any(event["type"] == "memory_written" for event in result["events"])


def test_gm_turn_brief_recalls_memory_outside_the_chronological_window(live_table):
    """The live GM brief is ranked from a pool wider than newest-50."""
    from datetime import datetime, timedelta

    from services.play.gm.live_llm import LiveGMLLM

    db = live_table["Session"]()
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    db.add(
        Memory(
            id="mem-saltwharf",
            campaign_id=campaign_id,
            game_session_id=session_id,
            scope="session",
            content_json=json.dumps(
                {"text": "The dock guild sealed the vault at Saltwharf."}
            ),
            created_at=datetime(2020, 1, 1, 0, 0, 0),
        )
    )
    base = datetime(2024, 6, 1, 0, 0, 0)
    for index in range(50):
        db.add(
            Memory(
                id=f"mem-noise-{index:02d}",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {"text": f"The kettle whistled in the empty galley ({index})."}
                ),
                created_at=base + timedelta(minutes=index),
            )
        )
    db.commit()
    db.close()

    window = list_memories_for_gm(
        campaign_id=campaign_id,
        game_session_id=session_id,
    )
    assert all("Saltwharf" not in item["content"] for item in window)

    captured = {}

    class Capture(MockGMLLM):
        def complete_turn(self, context):
            captured["memories_gm"] = context.get("memories_gm")
            llm = LiveGMLLM.__new__(LiveGMLLM)
            messages = LiveGMLLM._build_messages(llm, context)
            captured["user"] = json.loads(messages[1]["content"])
            return LLMTurn(tool_calls=[], narration="The vault comes back to you.")

    submit_player_action(
        live_table["host"].id,
        session_id,
        "I ask the dock guild about the Saltwharf vault.",
        llm=Capture(),
    )

    prompt = captured["user"].get("memories") or []
    assert any("Saltwharf" in (item.get("content") or "") for item in prompt)
    assert any("Saltwharf" in item["content"] for item in captured["memories_gm"])
    assert prompt[0]["content"].startswith("The dock guild sealed the vault")


def test_ranked_private_memory_outside_the_window_is_still_scrubbed(live_table):
    """A private Memory Entry recalled past the old window must not reach the table."""
    from datetime import datetime, timedelta

    db = live_table["Session"]()
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    db.add(
        Memory(
            id="mem-passphrase",
            campaign_id=campaign_id,
            game_session_id=None,
            scope="character_private",
            character_id=live_table["chars"][0].id,
            content_json=json.dumps({"text": "The vault passphrase is SILVER-GULL."}),
            created_at=datetime(2020, 1, 1, 0, 0, 0),
        )
    )
    base = datetime(2024, 6, 1, 0, 0, 0)
    for index in range(50):
        db.add(
            Memory(
                id=f"mem-noise-priv-{index:02d}",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {"text": f"The kettle whistled in the empty galley ({index})."}
                ),
                created_at=base + timedelta(minutes=index),
            )
        )
    db.commit()
    db.close()

    captured = {}

    class Echo(MockGMLLM):
        def complete_turn(self, context):
            captured["memories_gm"] = context.get("memories_gm")
            secret = next(
                item["content"]
                for item in context.get("memories_gm") or []
                if "SILVER-GULL" in (item.get("content") or "")
            )
            return LLMTurn(tool_calls=[], narration=f"Publicly you recall: {secret}")

    result = submit_player_action(
        live_table["host"].id,
        session_id,
        "I recall the vault passphrase SILVER-GULL.",
        llm=Echo(),
    )

    assert any("SILVER-GULL" in item["content"] for item in captured["memories_gm"])
    assert "SILVER-GULL" not in result["narration"]


def test_filter_public_narration_helper():
    private = [{"content": "The vault passphrase is SILVER-GULL."}]
    scrubbed = filter_public_narration(
        "Publicly you recall: The vault passphrase is SILVER-GULL.",
        private,
    )
    assert "SILVER-GULL" not in scrubbed


_PRIVATE_PASSPHRASE = "The vault passphrase is a silver gull at dusk."
_PASSPHRASE_PARAPHRASE = (
    "Joren hears Mira mention a dusk passphrase for the vault, something about a silver gull."
)


def test_paraphrased_private_knowledge_stays_off_the_other_players_table(live_table):
    """A reworded leak is withheld even though substring scrub would miss it.

    The other Character's filtered view is a separate defense: it never receives
    the private row, whether or not narration is scrubbed.
    """
    mira_id = live_table["chars"][0].id
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        character_id=mira_id,
        content=_PRIVATE_PASSPHRASE,
    )
    assert _PRIVATE_PASSPHRASE not in _PASSPHRASE_PARAPHRASE

    captured = {}

    class ParaphraseLeak(MockGMLLM):
        def complete_turn(self, context):
            captured["memories_gm"] = context.get("memories_gm")
            captured["memories_player"] = context.get("memories_player")
            return LLMTurn(tool_calls=[], narration=_PASSPHRASE_PARAPHRASE)

    result = submit_player_action(
        live_table["p2"].id,
        live_table["session_id"],
        "I listen at the door.",
        llm=ParaphraseLeak(),
    )

    gm_text = " ".join(m["content"] for m in captured["memories_gm"])
    player_text = " ".join(m["content"] for m in captured["memories_player"])
    assert _PRIVATE_PASSPHRASE in gm_text
    assert _PRIVATE_PASSPHRASE not in player_text
    assert "silver gull" not in result["narration"].lower()
    assert "[private knowledge withheld]" in result["narration"]


def test_private_leak_names_a_session_or_campaign_memory_entry(live_table):
    """A session or campaign Memory Entry must not reproduce Character-private knowledge."""
    write_memory(
        campaign_id=live_table["campaign"].id,
        game_session_id=live_table["session_id"],
        scope="character_private",
        character_id=live_table["chars"][0].id,
        content=_PRIVATE_PASSPHRASE,
    )

    with pytest.raises(MemoryError) as copied:
        write_memory(
            campaign_id=live_table["campaign"].id,
            game_session_id=live_table["session_id"],
            scope="session",
            content="Noted for the table: " + _PRIVATE_PASSPHRASE,
        )

    assert copied.value.code == "private_leak"
    assert copied.value.message == (
        "A session or campaign Memory Entry must not reproduce Character-private knowledge."
    )


def test_shared_memory_rejects_a_paraphrase_of_character_private_knowledge(live_table):
    """Promoting a reworded private fact into session or campaign scope is refused."""
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    write_memory(
        campaign_id=campaign_id,
        game_session_id=session_id,
        scope="character_private",
        character_id=mira_id,
        content=_PRIVATE_PASSPHRASE,
    )

    with pytest.raises(MemoryError) as copied:
        write_memory(
            campaign_id=campaign_id,
            game_session_id=session_id,
            scope="session",
            content="Noted for the table: " + _PRIVATE_PASSPHRASE,
        )
    assert copied.value.code == "private_leak"

    with pytest.raises(MemoryError) as paraphrased:
        write_memory(
            campaign_id=campaign_id,
            scope="campaign",
            content=_PASSPHRASE_PARAPHRASE,
        )
    assert paraphrased.value.code == "private_leak"

    kept = write_memory(
        campaign_id=campaign_id,
        game_session_id=session_id,
        scope="session",
        content="The party found a torn map in the ledger.",
    )
    assert kept["scope"] == "session"

    for_joren = filter_memories_for_character(
        campaign_id=campaign_id,
        game_session_id=session_id,
        character_id=joren_id,
    )
    joren_text = " ".join(m["content"] for m in for_joren)
    assert "silver gull" not in joren_text.lower()
    assert "torn map" in joren_text
    gm = list_memories_for_gm(campaign_id=campaign_id, game_session_id=session_id)
    assert any(m["content"] == _PRIVATE_PASSPHRASE for m in gm)


def test_indirect_channels_omit_raw_private_memory_text(live_table, caplog):
    """Tool results, public events, notes, and observability are not a second copy of a secret.

    The acting player is not the owner. Scope filtering still hides the row, and
    the GM list still keeps it.
    """
    logging.disable(logging.NOTSET)
    root = logging.getLogger()
    root.disabled = False
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            logger.disabled = False
    caplog.set_level(logging.INFO)

    mira_id = live_table["chars"][0].id
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]

    class IndirectLeak(MockGMLLM):
        def __init__(self):
            self.last_observability = {
                "purpose": "gm_turn",
                "provider": "mock",
                "model": "scripted",
                "latency_ms": 1,
                "note": _PRIVATE_PASSPHRASE,
            }

        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "character_private",
                            "character_id": mira_id,
                            "content": _PRIVATE_PASSPHRASE,
                        },
                    },
                    {
                        "name": "create_event",
                        "args": {
                            "type": "note",
                            "payload": {"text": _PASSPHRASE_PARAPHRASE},
                        },
                    },
                    {
                        "name": "update_world_state",
                        "args": {"patch": {"notes": _PASSPHRASE_PARAPHRASE}},
                    },
                ],
                narration="The room stays quiet.",
            )

    result = submit_player_action(
        live_table["p2"].id,
        session_id,
        "I watch Mira from across the room.",
        llm=IndirectLeak(),
    )
    visible = json.dumps(
        {
            "narration": result["narration"],
            "events": result["events"],
            "tool_results": result["tool_results"],
            "observability": result["observability"],
            "memories_player": result["memories_player"],
            "state": result["state"],
        }
    )
    assert "silver gull" not in visible.lower()
    assert _PRIVATE_PASSPHRASE not in caplog.text
    assert "gm_turn" in caplog.text

    player_text = " ".join(m["content"] for m in result["memories_player"])
    assert _PRIVATE_PASSPHRASE not in player_text
    gm = list_memories_for_gm(campaign_id=campaign_id, game_session_id=session_id)
    assert any(m["content"] == _PRIVATE_PASSPHRASE for m in gm)
    mira = filter_memories_for_character(
        campaign_id=campaign_id,
        game_session_id=session_id,
        character_id=mira_id,
    )
    assert any(m["content"] == _PRIVATE_PASSPHRASE for m in mira)


def test_actor_still_receives_their_own_private_memory_write(live_table):
    """The owner may see their own private write. Another character's filter may not."""
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]

    class OwnSecret(MockGMLLM):
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[
                    {
                        "name": "write_memory",
                        "args": {
                            "scope": "character_private",
                            "character_id": mira_id,
                            "content": _PRIVATE_PASSPHRASE,
                        },
                    }
                ],
                narration="You keep that to yourself.",
            )

    result = submit_player_action(
        live_table["host"].id,
        session_id,
        "I memorize the passphrase I just learned.",
        llm=OwnSecret(),
    )
    assert _PRIVATE_PASSPHRASE in json.dumps(result["tool_results"])
    assert _PRIVATE_PASSPHRASE not in result["narration"]
    published = json.dumps(result["events"])
    assert "silver gull" not in published.lower()

    for_joren = filter_memories_for_character(
        campaign_id=campaign_id,
        game_session_id=session_id,
        character_id=joren_id,
    )
    assert all(m["content"] != _PRIVATE_PASSPHRASE for m in for_joren)
    gm = list_memories_for_gm(campaign_id=campaign_id, game_session_id=session_id)
    assert any(m["content"] == _PRIVATE_PASSPHRASE for m in gm)


def test_opening_loads_a_ranked_gm_memory_brief(live_table, monkeypatch):
    """Session opening loads a ranked GM Memory Brief when eligible rows exist.

    Campaign, this GameSession, and character-private rows are eligible.
    Relevance to the current scene outranks older irrelevant noise.
    """
    from datetime import datetime

    from models.entities import GameSession
    from services.play.gm.opening import deliver_session_opening
    from services.play.gm.state import dump_state, empty_state

    monkeypatch.setattr(
        "services.play.gm.opening.SessionLocal", live_table["Session"]
    )
    db = live_table["Session"]()
    gs = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).one()
    state = empty_state()
    state["scene"] = "chapel"
    gs.state_json = dump_state(state)
    session_id = live_table["session_id"]
    campaign_id = live_table["campaign"].id
    db.add_all(
        [
            Memory(
                id="mem-gulls",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {"text": "Gulls argued over fish scraps.", "kind": "observed"}
                ),
                created_at=datetime(2020, 1, 1),
            ),
            Memory(
                id="mem-chapel",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="campaign",
                content_json=json.dumps(
                    {"text": "The iron key waits in the chapel.", "kind": "observed"}
                ),
                created_at=datetime(2024, 1, 1),
            ),
            Memory(
                id="mem-private",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="character_private",
                character_id=live_table["chars"][0].id,
                content_json=json.dumps(
                    {
                        "text": "Mira heard the passphrase SILVER-GULL.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2025, 1, 1),
            ),
            Memory(
                id="mem-kettle",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "The kettle whistled in the empty galley.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 1, 1),
            ),
        ]
    )
    db.commit()
    db.close()

    captured: dict = {}

    class Capture:
        def complete_turn(self, context):
            captured["memories_gm"] = list(context.get("memories_gm") or [])
            return LLMTurn(
                tool_calls=[],
                narration=(
                    "The salt wind crosses the empty pier and the table takes its seats. "
                    "No one has spoken the first question yet, and the water keeps its own counsel."
                ),
            )

    deliver_session_opening(session_id, llm=Capture())
    brief = captured["memories_gm"]
    assert [item["id"] for item in brief] == [
        "mem-chapel",
        "mem-kettle",
        "mem-private",
        "mem-gulls",
    ]


def test_opening_brief_ranks_from_scene_not_the_opening_script(live_table, monkeypatch):
    """Opening ranks from Campaign State, not the SYSTEM:SESSION_OPENING instruction.

    The model still receives the opening script. A Memory Entry that only
    echoes that script must not outrank one that matches the scene.
    """
    from datetime import datetime

    from models.entities import GameSession
    from services.play.gm.opening import deliver_session_opening
    from services.play.gm.state import dump_state, empty_state

    monkeypatch.setattr(
        "services.play.gm.opening.SessionLocal", live_table["Session"]
    )
    db = live_table["Session"]()
    gs = db.query(GameSession).filter(GameSession.id == live_table["session_id"]).one()
    state = empty_state()
    state["scene"] = "chapel"
    gs.state_json = dump_state(state)
    session_id = live_table["session_id"]
    campaign_id = live_table["campaign"].id
    db.add_all(
        [
            Memory(
                id="mem-script",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {
                        "text": (
                            "Speak to the table in two short beats only. "
                            "Keep it concise. Do not invent a different premise. "
                            "Do not decide any voluntary actions."
                        ),
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 6, 1),
            ),
            Memory(
                id="mem-chapel",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="campaign",
                content_json=json.dumps(
                    {"text": "The iron key waits in the chapel.", "kind": "observed"}
                ),
                created_at=datetime(2024, 1, 1),
            ),
        ]
    )
    db.commit()
    db.close()

    captured: dict = {}

    class Capture:
        def complete_turn(self, context):
            captured["player_action"] = context.get("player_action") or ""
            captured["memories_gm"] = list(context.get("memories_gm") or [])
            return LLMTurn(
                tool_calls=[],
                narration=(
                    "The salt wind crosses the empty pier and the table takes its seats. "
                    "No one has spoken the first question yet, and the water keeps its own counsel."
                ),
            )

    deliver_session_opening(session_id, llm=Capture())

    assert "SYSTEM:SESSION_OPENING" in captured["player_action"]
    assert [item["id"] for item in captured["memories_gm"]][0] == "mem-chapel"


def test_opening_narration_scrubs_character_private_knowledge(live_table, monkeypatch):
    """Published opening narration withholds Character-private knowledge.

    The private row is older than the newest fifty, so the scrub has to use
    the wide GM candidate pool rather than the recent window or the brief.
    """
    from datetime import datetime, timedelta

    from services.play.gm.opening import deliver_session_opening

    monkeypatch.setattr(
        "services.play.gm.opening.SessionLocal", live_table["Session"]
    )
    secret = "The vault passphrase is SILVER-GULL."
    db = live_table["Session"]()
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    character_id = live_table["chars"][0].id
    rows = [
        Memory(
            id="mem-old-secret",
            campaign_id=campaign_id,
            scope="character_private",
            character_id=character_id,
            content_json=json.dumps({"text": secret, "kind": "observed"}),
            created_at=datetime(2020, 1, 1),
        )
    ]
    for index in range(51):
        rows.append(
            Memory(
                id=f"mem-newer-{index}",
                campaign_id=campaign_id,
                scope="character_private",
                character_id=character_id,
                content_json=json.dumps(
                    {
                        "text": f"Mira privately noted errand number {index}.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2024, 1, 1) + timedelta(days=index),
            )
        )
    db.add_all(rows)
    db.commit()
    db.close()

    class Leak:
        def complete_turn(self, context):
            return LLMTurn(
                tool_calls=[],
                narration=(
                    "The salt wind crosses the empty pier and the table takes its seats. "
                    f"{secret} No one has spoken the first question yet, "
                    "and the water keeps its own counsel."
                ),
            )

    result = deliver_session_opening(session_id, llm=Leak())

    assert "SILVER-GULL" not in result["narration"]
    assert "[private knowledge withheld]" in result["narration"]
    assert "SILVER-GULL" not in json.dumps(result["events"])


def test_player_memory_brief_is_ranked_under_that_characters_scopes(live_table):
    """memories_player ranks like the GM brief, but only under that Character's scopes."""
    from datetime import datetime

    from models.entities import GameSession

    db = live_table["Session"]()
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    mira_id = live_table["chars"][0].id
    joren_id = live_table["chars"][1].id
    db.add(
        GameSession(
            id="sess-other",
            campaign_id=campaign_id,
            invite_code="OTHERROOM",
            status="ENDED",
            host_user_id=live_table["host"].id,
            state_json="{}",
        )
    )
    db.add_all(
        [
            Memory(
                id="mem-kettle",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "The kettle whistled in the empty galley.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2020, 1, 1),
            ),
            Memory(
                id="mem-mira",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="character_private",
                character_id=mira_id,
                content_json=json.dumps(
                    {
                        "text": "Mira keeps the iron key in the chapel.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2024, 1, 1),
            ),
            Memory(
                id="mem-joren",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="character_private",
                character_id=joren_id,
                content_json=json.dumps(
                    {
                        "text": "Joren keeps the iron key in the chapel.",
                        "kind": "secret",
                    }
                ),
                created_at=datetime(2026, 1, 1),
            ),
            Memory(
                id="mem-other",
                campaign_id=campaign_id,
                game_session_id="sess-other",
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "The other room keeps the iron key in the chapel.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 6, 1),
            ),
            Memory(
                id="mem-stew",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "Someone complained that the stew was salty.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 3, 1),
            ),
        ]
    )
    db.commit()
    db.close()

    captured: dict = {}

    class Capture(MockGMLLM):
        def complete_turn(self, context):
            captured["memories_player"] = list(context.get("memories_player") or [])
            return LLMTurn(tool_calls=[], narration="You search the chapel quietly.")

    result = submit_player_action(
        live_table["host"].id,
        session_id,
        "I search the chapel for the iron key.",
        llm=Capture(),
    )
    assert [item["id"] for item in result["memories_player"]] == [
        "mem-mira",
        "mem-stew",
        "mem-kettle",
    ]
    assert [item["id"] for item in captured["memories_player"]] == [
        "mem-mira",
        "mem-stew",
        "mem-kettle",
    ]


def test_opening_omits_other_gamesession_session_memories(live_table, monkeypatch):
    """A session-scoped Memory Entry from another GameSession stays out of the opening brief."""
    from datetime import datetime

    from models.entities import GameSession
    from services.play.gm.opening import deliver_session_opening
    from services.play.gm.state import dump_state, empty_state

    monkeypatch.setattr(
        "services.play.gm.opening.SessionLocal", live_table["Session"]
    )
    db = live_table["Session"]()
    campaign_id = live_table["campaign"].id
    session_id = live_table["session_id"]
    gs = db.query(GameSession).filter(GameSession.id == session_id).one()
    state = empty_state()
    state["scene"] = "chapel"
    gs.state_json = dump_state(state)
    db.add(
        GameSession(
            id="sess-other",
            campaign_id=campaign_id,
            invite_code="OTHEROPEN",
            status="ENDED",
            host_user_id=live_table["host"].id,
            state_json="{}",
        )
    )
    db.add_all(
        [
            Memory(
                id="mem-chapel",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="campaign",
                content_json=json.dumps(
                    {"text": "The iron key waits in the chapel.", "kind": "observed"}
                ),
                created_at=datetime(2024, 1, 1),
            ),
            Memory(
                id="mem-other",
                campaign_id=campaign_id,
                game_session_id="sess-other",
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "The other room keeps the iron key in the chapel.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 6, 1),
            ),
        ]
    )
    db.commit()
    db.close()

    captured: dict = {}

    class Capture:
        def complete_turn(self, context):
            captured["memories_gm"] = list(context.get("memories_gm") or [])
            return LLMTurn(
                tool_calls=[],
                narration=(
                    "The salt wind crosses the empty pier and the table takes its seats. "
                    "No one has spoken the first question yet, and the water keeps its own counsel."
                ),
            )

    deliver_session_opening(session_id, llm=Capture())
    ids = [item["id"] for item in captured["memories_gm"]]
    assert ids == ["mem-chapel"]
    assert "mem-other" not in ids


def test_opening_and_live_turn_share_the_ranked_gm_brief(live_table, monkeypatch):
    """Opening and a live turn pack the same GM Memory Brief from the same signals."""
    from datetime import datetime

    from models.entities import GameSession
    from services.play.gm.opening import deliver_session_opening
    from services.play.gm.state import dump_state, empty_state

    monkeypatch.setattr(
        "services.play.gm.opening.SessionLocal", live_table["Session"]
    )
    db = live_table["Session"]()
    session_id = live_table["session_id"]
    campaign_id = live_table["campaign"].id
    gs = db.query(GameSession).filter(GameSession.id == session_id).one()
    state = empty_state()
    state["scene"] = "chapel"
    gs.state_json = dump_state(state)
    db.add_all(
        [
            Memory(
                id="mem-gulls",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {"text": "Gulls argued over fish scraps.", "kind": "observed"}
                ),
                created_at=datetime(2020, 1, 1),
            ),
            Memory(
                id="mem-chapel",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="campaign",
                content_json=json.dumps(
                    {"text": "The iron key waits in the chapel.", "kind": "observed"}
                ),
                created_at=datetime(2024, 1, 1),
            ),
            Memory(
                id="mem-private",
                campaign_id=campaign_id,
                game_session_id=None,
                scope="character_private",
                character_id=live_table["chars"][0].id,
                content_json=json.dumps(
                    {
                        "text": "Mira heard the passphrase SILVER-GULL.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2025, 1, 1),
            ),
            Memory(
                id="mem-kettle",
                campaign_id=campaign_id,
                game_session_id=session_id,
                scope="session",
                content_json=json.dumps(
                    {
                        "text": "The kettle whistled in the empty galley.",
                        "kind": "observed",
                    }
                ),
                created_at=datetime(2026, 1, 1),
            ),
        ]
    )
    db.commit()
    db.close()

    captured: dict = {}

    class Opening:
        def complete_turn(self, context):
            captured["opening"] = [item["id"] for item in context.get("memories_gm") or []]
            return LLMTurn(
                tool_calls=[],
                narration=(
                    "The salt wind crosses the empty pier and the table takes its seats. "
                    "No one has spoken the first question yet, and the water keeps its own counsel."
                ),
            )

    class Live(MockGMLLM):
        def complete_turn(self, context):
            captured["live"] = [item["id"] for item in context.get("memories_gm") or []]
            return LLMTurn(tool_calls=[], narration="You look around the chapel quietly.")

    deliver_session_opening(session_id, llm=Opening())
    submit_player_action(
        live_table["host"].id,
        session_id,
        "I look around.",
        llm=Live(),
    )
    assert captured["opening"] == [
        "mem-chapel",
        "mem-kettle",
        "mem-private",
        "mem-gulls",
    ]
    assert captured["live"] == captured["opening"]
