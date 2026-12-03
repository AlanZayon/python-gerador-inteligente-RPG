"""Session opening — GM sets the table when a GameSession becomes ACTIVE."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from database import SessionLocal
from models.entities import Campaign, CampaignCharacter, GameSession, SessionPlayer
from services.play import hub as hub_module
from services.play.events import event_to_envelope
from services.play.gm.blueprint_brief import (
    brief_turn_metadata,
    build_blueprint_brief,
    load_manuscript_text,
    scrub_gm_secrets,
)
from services.play.gm.provider import resolve_gm_llm
from services.play.gm.state import load_state
from services.play.gm.tools import ToolContext, execute_tool
from services.play.gm.live_llm import validate_tool_calls
from services.play.gm.turn_trace import (
    build_turn_trace,
    lookup_retrieval_record,
    mechanical_dc_source,
    project_retrieval_correlation,
    project_turn_trace,
)
from services.rag.typed_retrieval import (
    bind_retrieval_request_id,
    emit_correlated_retrieval,
    reset_retrieval_request_id,
)
from services.play.memory import (
    list_character_private_candidates,
    ranked_memory_briefs,
    redact_private_text,
    scrub_table_narration,
)


logger = logging.getLogger(__name__)


def deliver_session_opening(
    session_id: str,
    *,
    llm: Any | None = None,
    retrieve_fn=None,
) -> dict:
    """Narrate the cold open and seed Campaign State. Safe to call once after start."""
    llm = llm or resolve_gm_llm()
    request_id = str(uuid.uuid4())
    db = SessionLocal()
    retrieval_token = None
    try:
        retrieval_token = bind_retrieval_request_id(request_id)
        gs = db.query(GameSession).filter(GameSession.id == session_id).first()
        if not gs or gs.status != "ACTIVE":
            return {"narration": None, "skipped": True}
        campaign = db.query(Campaign).filter(Campaign.id == gs.campaign_id).first()
        players = (
            db.query(SessionPlayer)
            .filter(SessionPlayer.game_session_id == session_id)
            .all()
        )
        party = []
        for sp in players:
            if not sp.character_id:
                continue
            ch = (
                db.query(CampaignCharacter)
                .filter(CampaignCharacter.id == sp.character_id)
                .first()
            )
            if ch:
                party.append({"name": ch.display_name, "character_id": ch.id})

        blueprint = {}
        if campaign and campaign.blueprint_json:
            try:
                blueprint = json.loads(campaign.blueprint_json)
            except json.JSONDecodeError:
                blueprint = {}

        host_player = next((p for p in players if p.user_id == gs.host_user_id), players[0] if players else None)
        actor_user_id = host_player.user_id if host_player else gs.host_user_id
        actor_character_id = host_player.character_id if host_player else None

        ctx = ToolContext(
            db,
            gs,
            actor_user_id,
            actor_character_id,
            book_id=campaign.book_id if campaign else None,
            retrieve_fn=retrieve_fn,
        )
        blueprint_brief = build_blueprint_brief(
            blueprint,
            ctx.state,
            load_manuscript_text(campaign),
            mode="session_opening",
        )
        player_action = (
            "SYSTEM:SESSION_OPENING — The session just started. "
            "Speak to the table in two short beats only, using blueprint_brief.opening: "
            "(1) the overview, "
            "(2) the start_hook as the live situation. "
            "Keep it concise (roughly 120–220 words total). "
            "Do not invent a different premise. Do not decide any PC's voluntary actions. "
            "Use update_world_state to set scene and location from that brief."
        )
        # Rank from the Blueprint Brief and Campaign State. The opening
        # instruction stays in the model context and must not act as the
        # player action, or its wording outranks the scene.
        briefs = ranked_memory_briefs(
            campaign_id=gs.campaign_id,
            game_session_id=session_id,
            character_id=actor_character_id,
            player_action="",
            blueprint_brief=blueprint_brief,
            campaign_state=ctx.state,
            db=db,
        )
        memories_gm = briefs["memories_gm"]
        memories_player = briefs["memories_player"]
        context = {
            "purpose": "session_opening",
            "player_action": player_action,
            "actor_user_id": actor_user_id,
            "actor_character_id": actor_character_id,
            "character_name": "the table",
            "party": party,
            "campaign_state": ctx.state,
            "blueprint": blueprint,
            "blueprint_brief": blueprint_brief,
            "session_status": gs.status,
            "book_id": campaign.book_id if campaign else None,
            "rules_excerpts": [],
            "memories_gm": memories_gm,
            "memories_player": memories_player,
        }

        turn = llm.complete_turn(context)
        for call in validate_tool_calls(turn.tool_calls or []):
            execute_tool(ctx, call["name"], call.get("args") or {})

        narration = (turn.narration or "").strip()
        # Opening should be a real cold open, not a meta "I'll set the scene".
        needs_narration = (
            not narration
            or len(narration) < 80
            or narration.lower().startswith(("i'll ", "i will ", "let me ", "okay"))
        )
        if (needs_narration or ctx.tool_results) and hasattr(llm, "narrate_after_tools"):
            follow = llm.narrate_after_tools(
                {**context, "pending_narration": turn.narration},
                ctx.tool_results,
            )
            if follow and len(follow.strip()) > len(narration):
                narration = follow.strip()
        if not narration:
            campaign_bits = blueprint_brief.get("campaign") or {}
            opening_bits = blueprint_brief.get("opening") or {}
            title = (campaign_bits.get("title") or "").strip() or "the adventure"
            overview = (opening_bits.get("overview") or "").strip()
            start_hook = (opening_bits.get("start_hook") or overview).strip()
            overview = scrub_gm_secrets(overview, blueprint_brief)
            start_hook = scrub_gm_secrets(start_hook, blueprint_brief)
            if overview or start_hook:
                narration = (
                    f"Campaign brief — {title}. {overview} "
                    f"Opening situation: {start_hook} "
                    "What do you do?"
                )
            else:
                narration = f"{title}. What do you do?"
            if (overview or start_hook) and not ctx.state.get("scene"):
                execute_tool(
                    ctx,
                    "update_world_state",
                    {
                        "patch": {
                            "scene": "Session opening",
                            "location": ctx.state.get("location") or "the starting place",
                            "notes": [overview[:160], start_hook[:160]],
                        }
                    },
                )

        # Same wide private pool as a live turn: every character-private row,
        # including ones older than the chronological window and the brief.
        private_rows = list_character_private_candidates(
            campaign_id=gs.campaign_id,
            game_session_id=session_id,
            db=db,
        )
        narration = scrub_table_narration(narration, private_rows)
        narration = scrub_gm_secrets(narration, blueprint_brief)
        from services.play.gm.runtime import summarize_tool_validation

        brief_meta = brief_turn_metadata(blueprint_brief)
        tool_validation = redact_private_text(
            summarize_tool_validation(ctx.tool_results),
            private_rows,
        )
        lookup_records = [
            record
            for record in (lookup_retrieval_record(item) for item in ctx.tool_results)
            if record is not None
        ]
        retrieval = None
        if lookup_records:
            # No pre-turn rules retrieval on an opening. Any weak lookup stays weak.
            retrieval = project_retrieval_correlation(
                opening_excerpts=None,
                opening_weak=False,
                opening_reason=None,
                tool_results=ctx.tool_results,
                turn_retrieval_weak=any(record["retrieval_weak"] for record in lookup_records),
                include_opening=False,
            )
            book_id = campaign.book_id if campaign else None
            for record in retrieval["retrievals"]:
                emit_correlated_retrieval(request_id, book_id, record)
        pending = ctx.state.get("pending_check") if isinstance(ctx.state, dict) else None
        observability = redact_private_text(
            build_turn_trace(
                request_id=request_id,
                purpose="session_opening",
                llm=llm,
                brief_meta=brief_meta,
                tool_validation=tool_validation,
                include_rules_context=bool(lookup_records),
                retrieval=retrieval,
                dc_source=mechanical_dc_source(pending),
            ),
            private_rows,
        )

        ctx.append_event(
            "gm_narration",
            {
                "text": narration,
                "player_action": "SYSTEM:SESSION_OPENING",
                "kind": "session_opening",
                "observability": project_turn_trace(observability),
            },
        )
        ctx.persist_state(bump_version=True)
        envelopes = [event_to_envelope(ev) for ev in ctx._pending_publish]
        db.commit()
        for envelope in envelopes:
            hub_module.default_hub.publish(session_id, envelope)

        audio_dict = None
        try:
            from services.play.gm.voice_out import gm_audio_envelope, synthesize_table_audio

            speaker = getattr(turn, "speaker", None) or getattr(llm, "last_speaker", None) or "gm"
            voice_direction = getattr(turn, "voice_direction", None)
            if getattr(llm, "last_voice_direction", None) is not None:
                voice_direction = llm.last_voice_direction
            audio_dict = synthesize_table_audio(
                text=narration,
                speaker=speaker,
                voice_direction=voice_direction,
                tts=None,
            )
            if audio_dict:
                audio_dict["speaker"] = speaker
                hub_module.default_hub.publish(
                    session_id,
                    gm_audio_envelope(
                        session_id=session_id,
                        actor_id=actor_user_id,
                        audio_dict=audio_dict,
                        extra_payload={"kind": "session_opening"},
                    ),
                )
        except Exception:
            logger.exception(
                "Opening TTS failed request_id=%s session_id=%s",
                request_id,
                session_id,
            )
            audio_dict = None

        logger.info(
            "gm_opening request_id=%s session_id=%s provider=%s has_audio=%s "
            "brief_version=%s brief_sha256=%s brief_chars=%s brief_token_estimate=%s "
            "tool_validation=%s prompt_version=%s memory_brief_version=%s "
            "latency_ms=%s prompt_tokens=%s completion_tokens=%s dc_source=%s",
            request_id,
            session_id,
            observability.get("provider"),
            bool(audio_dict),
            brief_meta["brief_version"],
            brief_meta["brief_sha256"],
            brief_meta["brief_chars"],
            brief_meta["brief_token_estimate"],
            tool_validation,
            observability.get("prompt_version"),
            observability.get("memory_brief_version"),
            observability.get("latency_ms"),
            observability.get("prompt_tokens"),
            observability.get("completion_tokens"),
            observability.get("dc_source"),
        )
        db.refresh(gs)
        return {
            "narration": narration,
            "state": load_state(gs.state_json),
            "state_version": gs.state_version,
            "events": ctx.events_out,
            "observability": project_turn_trace(observability),
            "audio": audio_dict,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        if retrieval_token is not None:
            reset_retrieval_request_id(retrieval_token)
        db.close()
