"""GM play turns and lookup_rules respect Retrieval Weak.

Seam: submit_player_action with MockGMLLM (BookIndex boundary injected or absent).
Catches a weak turn publishing a book-shaped or bare rule (DC, dice procedure),
a soft-filled DC relabeled via rag_hit, a preset or unconfirmed model DC
spoken without a label, a lookup retry shut out before the tool-round limit,
and one strong lookup laundering a different weak lookup.
Misses lore query templates (ticket 05), a live gateway, and off-topic hits
that carry a real score with no configured floor.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from models.entities import Campaign, CampaignCharacter, Job, User
from services.play.gm import submit_player_action
from services.play.gm.live_llm import LiveGMLLM
from services.play.gm.mock_llm import LLMTurn, MockGMLLM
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
    host = User(clerk_id="host-weak", email="host-weak@ex.com")
    p2 = User(clerk_id="p2-weak", email="p2-weak@ex.com")
    db.add_all([host, p2])
    db.commit()
    for user in (host, p2):
        db.refresh(user)

    blueprint = {"title": "Salt", "premise": "Storms gather."}
    job = Job(
        id="job-weak",
        user_id=host.id,
        status="completed",
        blueprint_json=json.dumps(blueprint),
        book_id="book-phase2-04-absent",
        system_preset="dnd5e",
        campaign_s3_key="c.md",
    )
    db.add(job)
    db.commit()
    campaign = Campaign(
        job_id=job.id,
        host_user_id=host.id,
        book_id="book-phase2-04-absent",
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


class _CaptureLLM(MockGMLLM):
    def __init__(self):
        self.context = None

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(tool_calls=[], narration="Fog sits on the quay.")


class _LookupLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "climb DC"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(tool_calls=[], narration="Fog sits on the quay.")

    def narrate_after_tools(self, context, tool_results):
        return "Fog sits on the quay."


def _lookup_payload(result: dict) -> dict:
    lookup = next(item for item in result["tool_results"] if item["name"] == "lookup_rules")
    return lookup["result"]["result"]


def test_play_turn_shows_retrieval_weak_when_the_book_index_is_missing(live_table):
    llm = _CaptureLLM()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the quay.",
        llm=llm,
        speak=False,
    )

    evidence = llm.context["rules_evidence"]
    assert evidence["retrieval_weak"] is True
    assert evidence["reason"] == "no_index"
    assert evidence["scores"] == []
    instruction = evidence["instruction"].lower()
    assert "insufficient" in instruction
    assert "do not assert specific book rules" in instruction
    assert result["narration"]
    assert "fog sits on the quay" in result["narration"].lower()


def test_lookup_rules_reports_retrieval_weak_for_a_missing_index(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_LookupLLM(),
        speak=False,
    )
    payload = _lookup_payload(result)
    assert payload["retrieval_weak"] is True
    assert payload["reason"] == "no_index"
    assert payload["scores"] == []
    assert "do not assert specific book rules" in payload["instruction"].lower()
    assert payload.get("confirmed") is not True


def test_live_prompt_signals_insufficient_book_evidence_when_retrieval_is_weak(live_table):
    seen = {}

    def fake_chat(*, messages, tools, model, purpose, temperature, max_tokens):
        seen["messages"] = messages
        return {
            "message": {"role": "assistant", "content": "Fog sits on the quay."},
            "tool_calls": [],
            "usage": {},
            "model": model,
            "latency_ms": 1.0,
        }

    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the quay.",
        llm=LiveGMLLM(chat_fn=fake_chat),
        speak=False,
    )
    prompt = json.dumps(seen["messages"])
    assert "insufficient" in prompt.lower()
    assert "do not assert specific book rules" in prompt.lower()
    assert result["narration"]
    assert "fog sits on the quay" in result["narration"].lower()


class _AssertingLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[],
            narration="The book confirms the climb DC is 18. Fog sits on the quay.",
        )


def test_weak_retrieval_does_not_publish_a_book_rule_as_fact(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_AssertingLLM(),
        speak=False,
    )
    narration = result["narration"]
    assert "fog sits on the quay" in narration.lower()
    assert "book confirms" not in narration.lower()
    assert "18" not in narration


class _BareRuleLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[],
            narration="The climb DC is 18. Fog sits on the quay.",
        )


def test_weak_retrieval_does_not_publish_a_bare_climb_dc(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_BareRuleLLM(),
        speak=False,
    )
    narration = result["narration"]
    assert "fog sits on the quay" in narration.lower()
    assert "The climb DC is 18." not in narration
    assert "18" not in narration


class _ProcedureLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[],
            narration="Attacks use a d20. Eighteen gulls wheel over the quay.",
        )


def test_weak_retrieval_drops_a_dice_procedure_and_keeps_atmosphere(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I watch the gulls.",
        llm=_ProcedureLLM(),
        speak=False,
    )
    narration = result["narration"]
    assert "eighteen gulls" in narration.lower()
    assert "attacks use" not in narration.lower()
    assert "d20" not in narration.lower()


def _supported_climb(**_):
    return {
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": "Climbing is an Athletics check.",
                "score": 0.74,
                "chunk_id": "c1",
                "page_start": 12,
                "page_end": 12,
            }
        ],
    }


_TYPED_DECISION = {
    "top_k": 4,
    "score_floor": 0.75,
    "floor_configured": True,
    "floor_calibrated": False,
}


def _typed_with_decision(*, book_id, query, top_k=4, **_):
    return {
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": "Climbing is an Athletics check.",
                "score": 0.81,
                "chunk_id": "c1",
                "page_start": 4,
                "page_end": 5,
            }
        ],
        "decision": dict(_TYPED_DECISION),
    }


class _DecisionLLM(MockGMLLM):
    def __init__(self):
        self.context = None

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "climb check"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(tool_calls=[], narration="Fog sits on the quay.")

    def narrate_after_tools(self, context, tool_results):
        return "Fog sits on the quay."


def _raising_retrieve(**_):
    raise RuntimeError("faiss down")


def test_retrieve_exception_stays_weak_with_a_distinct_reason(live_table):
    llm = _CaptureLLM()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_LookupLLM(),
        retrieve_fn=_raising_retrieve,
        speak=False,
    )
    evidence_turn = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the quay.",
        llm=llm,
        retrieve_fn=_raising_retrieve,
        speak=False,
    )
    assert llm.context["rules_evidence"]["retrieval_weak"] is True
    assert llm.context["rules_evidence"]["reason"] == "retrieve_error"
    payload = _lookup_payload(result)
    assert payload["retrieval_weak"] is True
    assert payload["reason"] == "retrieve_error"
    assert "fog sits on the quay" in evidence_turn["narration"].lower()


def test_play_and_lookup_pass_through_the_retrieval_decision(live_table):
    llm = _DecisionLLM()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=llm,
        retrieve_fn=_typed_with_decision,
        speak=False,
    )
    assert llm.context["rules_evidence"]["decision"] == _TYPED_DECISION
    assert _lookup_payload(result)["decision"] == _TYPED_DECISION

    seen = {}

    def fake_chat(*, messages, tools, model, purpose, temperature, max_tokens):
        seen["messages"] = messages
        return {
            "message": {"role": "assistant", "content": "Fog sits on the quay."},
            "tool_calls": [],
            "usage": {},
            "model": model,
            "latency_ms": 1.0,
        }

    submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I look along the quay.",
        llm=LiveGMLLM(chat_fn=fake_chat),
        retrieve_fn=_typed_with_decision,
        speak=False,
    )
    user = json.loads(seen["messages"][1]["content"])
    assert user["rules_evidence"]["decision"] == _TYPED_DECISION


def test_supported_retrieval_still_publishes_a_stated_climb_dc(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_BareRuleLLM(),
        retrieve_fn=_supported_climb,
        speak=False,
    )
    assert "The climb DC is 18." in result["narration"]
    assert "fog sits on the quay" in result["narration"].lower()


class _RetryLookupLLM(MockGMLLM):
    def __init__(self):
        self.issued = 0

    def complete_turn(self, context):
        self.issued = 1
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "climb 1"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        self.issued += 1
        if self.issued <= 3:
            return LLMTurn(
                tool_calls=[
                    {"name": "lookup_rules", "args": {"query": f"climb {self.issued}"}}
                ],
                narration="",
            )
        return LLMTurn(tool_calls=[], narration="Fog sits on the quay.")

    def narrate_after_tools(self, context, tool_results):
        return "The book confirms the climb DC is 18. Fog sits on the quay."


def test_weak_lookup_may_retry_within_the_existing_tool_round_limit(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_RetryLookupLLM(),
        speak=False,
    )
    lookups = [item for item in result["tool_results"] if item["name"] == "lookup_rules"]
    assert len(lookups) == 3
    for item in lookups:
        payload = item["result"]["result"]
        assert payload["retrieval_weak"] is True
        assert payload["reason"] == "no_index"
    assert "fog sits on the quay" in result["narration"].lower()
    assert "18" not in result["narration"]


class _SoftFillLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "athletics climb"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(
            tool_calls=[
                {
                    "name": "request_roll",
                    "args": {
                        "character_id": context.get("actor_character_id"),
                        "skill": "Athletics",
                        "notation": "1d20",
                        "reason": "climb the wall",
                    },
                }
            ],
            narration="Mira stands at the wall.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "Mira stands at the wall."


class _SoftFillSpokenLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "athletics climb"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(
            tool_calls=[
                {
                    "name": "request_roll",
                    "args": {
                        "character_id": context.get("actor_character_id"),
                        "skill": "Athletics",
                        "notation": "1d20",
                        "reason": "climb the wall",
                    },
                }
            ],
            narration="Mira, make an Athletics check.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "Mira, make an Athletics check."


def test_soft_fill_keeps_the_preset_label_when_narration_already_asks_for_a_roll(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_SoftFillSpokenLLM(),
        speak=False,
    )
    narration = result["narration"].lower()
    pending = result["state"]["pending_check"]
    assert pending["dc_source"] == "preset_scale"
    assert pending["rag_hit"] is False
    assert "preset scale" in narration
    assert "not a book rule" in narration


class _ModelDcWeakLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "climb DC"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(
            tool_calls=[
                {
                    "name": "request_roll",
                    "args": {
                        "character_id": context.get("actor_character_id"),
                        "skill": "Athletics",
                        "notation": "1d20",
                        "dc": 18,
                        "reason": "climb the wall",
                    },
                }
            ],
            narration="Mira stands at the wall.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "Mira stands at the wall."


def test_model_dc_while_weak_is_not_spoken_as_a_book_rule(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_ModelDcWeakLLM(),
        speak=False,
    )
    narration = result["narration"]
    pending = result["state"]["pending_check"]
    assert pending["dc"] == 18
    assert pending["dc_source"] == "model"
    assert pending["rag_hit"] is False
    assert "mira stands at the wall" in narration.lower()
    assert "not confirmed by the book" in narration.lower()
    assert "book confirms" not in narration.lower()


def test_weak_lookup_does_not_launder_soft_fill_into_a_book_backed_dc(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wall.",
        llm=_SoftFillLLM(),
        speak=False,
    )
    pending = result["state"]["pending_check"]
    rolled = next(event for event in result["events"] if event["type"] == "roll_requested")
    assert pending["dc"] == 15
    assert pending["dc_source"] == "preset_scale"
    assert pending["rag_hit"] is False
    assert rolled["payload"]["dc_source"] == "preset_scale"
    assert "preset" in result["narration"].lower()
    assert "book confirms" not in result["narration"].lower()


def _supported_or_weak(*, book_id, query, top_k=4, **_):
    if "missing page" in (query or ""):
        return {"retrieval_weak": True, "reason": "empty", "results": []}
    return {
        "retrieval_weak": False,
        "reason": None,
        "results": [
            {
                "text": "Climbing is an Athletics check.",
                "score": 0.74,
                "chunk_id": "c1",
                "page_start": 12,
                "page_end": 12,
            }
        ],
    }


class _SupportedNarrationLLM(MockGMLLM):
    def __init__(self):
        self.context = None

    def complete_turn(self, context):
        self.context = context
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "missing page"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(
            tool_calls=[],
            narration="The book confirms climbing is an Athletics check. Fog sits on the quay.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "The book confirms climbing is an Athletics check. Fog sits on the quay."


def _mixed_strength(*, book_id, query, top_k=4, **_):
    q = (query or "").lower()
    if "gull weather" in q:
        return {
            "retrieval_weak": False,
            "reason": None,
            "results": [
                {
                    "text": "Storms gather over the quay.",
                    "score": 0.82,
                    "chunk_id": "w1",
                }
            ],
        }
    return {"retrieval_weak": True, "reason": "empty", "results": []}


class _MixedLookupLLM(MockGMLLM):
    def __init__(self):
        self.context = None
        self.calls = 0

    def complete_turn(self, context):
        self.context = context
        self.calls = 1
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "gull weather"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        self.calls += 1
        if self.calls == 2:
            return LLMTurn(
                tool_calls=[{"name": "lookup_rules", "args": {"query": "climb dc page"}}],
                narration="",
            )
        return LLMTurn(
            tool_calls=[],
            narration="The climb DC is 18. Fog sits on the quay.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "The climb DC is 18. Fog sits on the quay."


def test_a_strong_lookup_does_not_launder_another_weak_lookup(live_table):
    llm = _MixedLookupLLM()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=llm,
        retrieve_fn=_mixed_strength,
        speak=False,
    )
    assert llm.context["rules_evidence"]["retrieval_weak"] is True
    narration = result["narration"]
    assert "fog sits on the quay" in narration.lower()
    assert "The climb DC is 18." not in narration
    assert "18" not in narration


def _opening_weak_lookup_strong(*, book_id, query, top_k=4, **_):
    if "page 12 climb" in (query or "").lower():
        return {
            "retrieval_weak": False,
            "reason": None,
            "results": [
                {
                    "text": "Climbing is an Athletics check.",
                    "score": 0.8,
                    "chunk_id": "c1",
                }
            ],
        }
    return {"retrieval_weak": True, "reason": "empty", "results": []}


class _StrongLookupLLM(MockGMLLM):
    def complete_turn(self, context):
        return LLMTurn(
            tool_calls=[{"name": "lookup_rules", "args": {"query": "page 12 climb"}}],
            narration="",
        )

    def continue_with_tools(self, context, tool_results):
        return LLMTurn(
            tool_calls=[],
            narration="The book confirms climbing is an Athletics check. Fog sits on the quay.",
        )

    def narrate_after_tools(self, context, tool_results):
        return "The book confirms climbing is an Athletics check. Fog sits on the quay."


def test_one_strong_lookup_can_support_a_weak_opening(live_table):
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the wet piling.",
        llm=_StrongLookupLLM(),
        retrieve_fn=_opening_weak_lookup_strong,
        speak=False,
    )
    narration = result["narration"].lower()
    assert "book confirms" in narration
    assert "fog sits on the quay" in narration


def test_a_weak_retry_does_not_erase_supported_turn_evidence(live_table):
    llm = _SupportedNarrationLLM()
    result = submit_player_action(
        live_table["host"].id,
        live_table["session_id"],
        "I climb the mast.",
        llm=llm,
        retrieve_fn=_supported_or_weak,
        speak=False,
    )
    evidence = llm.context["rules_evidence"]
    assert evidence["retrieval_weak"] is False
    assert evidence["scores"] == [0.74]
    assert "insufficient" not in evidence["instruction"].lower()
    assert "book confirms" in result["narration"].lower()
    assert "fog sits on the quay" in result["narration"].lower()
