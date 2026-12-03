"""GameMasterRuntime — one exclusive flight per call site (caller holds lock)."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from database import SessionLocal
from models.entities import Campaign, CampaignCharacter, GameSession, Job, SessionPlayer
from services.play import hub as hub_module
from services.play.events import event_to_envelope
from services.play.gm.agency import scrub_dice_totals_from_narration, scrub_unsolicited_pc_actions
from services.play.gm.blueprint_brief import (
    brief_turn_metadata,
    build_blueprint_brief,
    load_manuscript_text,
    scrub_gm_secrets,
)
from services.play.gm.combat import combat_is_active, combat_policy_for_turn
from services.play.gm.errors import ActionError
from services.play.gm.live_llm import MAX_TOOL_ROUNDS, validate_tool_calls
from services.play.gm.provider import resolve_gm_llm
from services.play.gm.rag_context import (
    retrieve_gm_rules,
    turn_evidence_is_weak,
    withhold_unconfirmed_book_rules,
)
from services.play.gm.roll_call_speech import ensure_spoken_roll_call, has_wait_meta
from services.play.gm.state import load_state
from services.play.gm.turn_trace import (
    build_turn_trace,
    mechanical_dc_source,
    project_retrieval_correlation,
    project_turn_trace,
)
from services.rag.typed_retrieval import (
    bind_retrieval_request_id,
    emit_correlated_retrieval,
    reset_retrieval_request_id,
)
from services.play.gm.tools import DiceRng, ToolContext, execute_tool, resolve_roll_call
from services.play.memory import (
    list_character_private_candidates,
    ranked_memory_briefs,
    redact_private_text,
    scrub_table_narration,
)

logger = logging.getLogger(__name__)

LOOKUP_TOOLS = {"lookup_rules"}
# Run alongside a rules lookup instead of being dropped for the follow-up round.
EARLY_TOOLS = {"begin_combat"}
IMMEDIATE_PC_DICE = {"roll_dice", "perform_check"}
COMBAT_GATE_ERRORS = {"combat_required", "initiative_required"}


def _needs_table_narration(text: str, has_tools: bool) -> bool:
    """True when the model returned planning fluff instead of table narration."""
    raw = (text or "").strip()
    if not raw:
        return True
    if has_wait_meta(raw):
        return True
    if has_tools and len(raw) < 80:
        return True
    lower = raw.lower()
    meta_prefixes = (
        "i'll ",
        "i will ",
        "let me ",
        "okay",
        "i am ",
        "i'm ",
        "i'm reading",
        "i am reading",
        "reading the campaign",
        "preparing the scene",
        "checking the",
        "looking at the state",
    )
    return any(lower.startswith(p) or p in lower[:80] for p in meta_prefixes)


def _sheet_brief(character: CampaignCharacter | None) -> dict:
    from services.sheet_extraction import normalize_sheet_structure

    if not character:
        return {}
    try:
        sheet = json.loads(character.sheet_json or "{}")
    except json.JSONDecodeError:
        sheet = {}
    if not isinstance(sheet, dict):
        sheet = {}
    normalized = normalize_sheet_structure(sheet)
    return {
        "name": normalized.get("name") or character.display_name,
        "class": normalized.get("class") or "",
        "level": normalized.get("level") or "",
        "abilities": str(normalized.get("abilities") or "")[:400],
        "equipment": str(normalized.get("equipment") or "")[:300],
        "raw_excerpt": str(normalized.get("raw_excerpt") or "")[:500],
        "ability_scores": normalized.get("ability_scores") or {},
        "skills": normalized.get("skills") or {},
        "modifiers": normalized.get("modifiers") or {},
    }


def summarize_tool_validation(tool_results: list[dict]) -> dict[str, Any]:
    """Accept/reject counts and functional reasons. Tool args and payloads stay out."""
    outcomes: list[dict[str, str]] = []
    accepted = 0
    rejected = 0
    for item in tool_results or []:
        if not isinstance(item, dict):
            continue
        result = item.get("result") if isinstance(item.get("result"), dict) else {}
        ok = bool(result.get("ok"))
        outcome: dict[str, str] = {
            "tool": str(item.get("name") or ""),
            "outcome": "accepted" if ok else "rejected",
        }
        if ok:
            accepted += 1
        else:
            rejected += 1
            reason = result.get("error") or "rejected"
            outcome["reason"] = str(reason)[:80]
        outcomes.append(outcome)
    return {"accepted": accepted, "rejected": rejected, "outcomes": outcomes}


def _redact_stored_events(ctx: ToolContext, private_memories: list[dict]) -> None:
    """Published events are table-wide, so they cannot carry private memory text."""
    for ev in ctx._pending_publish:
        try:
            payload = json.loads(ev.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        ev.payload_json = json.dumps(
            redact_private_text(payload, private_memories),
            ensure_ascii=False,
        )
    for out in ctx.events_out:
        out["payload"] = redact_private_text(out.get("payload"), private_memories)


def _format_tool_validation(summary: dict[str, Any]) -> str:
    parts = [f"accepted={summary['accepted']}", f"rejected={summary['rejected']}"]
    for item in summary["outcomes"]:
        if item["outcome"] == "rejected":
            parts.append(f"{item['tool']}:rejected:{item.get('reason', 'rejected')}")
        else:
            parts.append(f"{item['tool']}:accepted")
    return " ".join(parts)


def _run_one_tool(ctx: ToolContext, call: dict, request_id: str, session_id: str) -> dict:
    tool_name = call["name"]
    try:
        tool_out = execute_tool(ctx, call["name"], call.get("args") or {})
    except Exception as exc:  # noqa: BLE001
        logger.exception("gm_tool_failed tool=%s session_id=%s", tool_name, session_id)
        tool_out = {"ok": False, "error": str(exc)[:200]}
        ctx.tool_results.append(
            {"name": tool_name, "args": call.get("args") or {}, "result": tool_out}
        )
    if ctx.tool_results:
        ctx.tool_results[-1]["id"] = call.get("id")
    logger.info(
        "gm_tool request_id=%s session_id=%s tool=%s ok=%s",
        request_id,
        session_id,
        tool_name,
        bool((tool_out or {}).get("ok")),
    )
    return tool_out


def _run_tool_loop(
    llm: Any,
    ctx: ToolContext,
    context: dict,
    turn,
    request_id: str,
    session_id: str,
):
    for round_i in range(MAX_TOOL_ROUNDS):
        calls = validate_tool_calls(turn.tool_calls or [])
        if not calls:
            break
        lookups = [c for c in calls if c["name"] in LOOKUP_TOOLS]
        others = [c for c in calls if c["name"] not in LOOKUP_TOOLS]
        can_continue = lookups and round_i < MAX_TOOL_ROUNDS - 1 and hasattr(llm, "continue_with_tools")
        if can_continue:
            lookup_results = []
            for call in lookups + [c for c in others if c["name"] in EARLY_TOOLS]:
                _run_one_tool(ctx, call, request_id, session_id)
                lookup_results.append(ctx.tool_results[-1])
            for call in others:
                if call["name"] in EARLY_TOOLS:
                    continue
                lookup_results.append(
                    {
                        "id": call.get("id"),
                        "name": call["name"],
                        "result": {
                            "ok": False,
                            "error": "deferred",
                            "message": "Not executed. Re-issue after reading the rules.",
                        },
                    }
                )
            try:
                turn = llm.continue_with_tools(context, lookup_results)
            except Exception:
                logger.exception("gm_continue_with_tools_failed session_id=%s", session_id)
                break
            continue
        if context.get("purpose") == "roll_resolution":
            others = [c for c in others if c["name"] != "request_roll"]
        if any(c["name"] == "request_roll" for c in others):
            others = [c for c in others if c["name"] not in IMMEDIATE_PC_DICE]
        executed = []
        for call in lookups + others:
            _run_one_tool(ctx, call, request_id, session_id)
            executed.append(ctx.tool_results[-1])
        gated = any(_is_combat_gate(tr) for tr in executed)
        if gated and round_i < MAX_TOOL_ROUNDS - 1 and hasattr(llm, "continue_with_tools"):
            try:
                turn = llm.continue_with_tools(context, executed)
            except Exception:
                logger.exception("gm_continue_with_tools_failed session_id=%s", session_id)
                break
            continue
        break
    return turn


def _is_combat_gate(tool_result: dict) -> bool:
    return (tool_result.get("result") or {}).get("error") in COMBAT_GATE_ERRORS


def run_gm_flight(
    session_id: str,
    user_id: str,
    character_id: str,
    player_action: str,
    llm: Any | None = None,
    dice_rng: DiceRng | None = None,
    retrieve_fn=None,
    tts: Any | None = None,
    speak: bool = True,
    purpose: str = "gm_turn",
    pending_id: str | None = None,
    chosen_skill: str | None = None,
    chosen_index: int | None = None,
) -> dict:
    llm = llm or resolve_gm_llm()
    purpose = purpose or "gm_turn"
    request_id = str(uuid.uuid4())
    db = SessionLocal()
    retrieval_token = bind_retrieval_request_id(request_id)
    try:
        gs = db.query(GameSession).filter(GameSession.id == session_id).first()
        if not gs:
            raise ActionError("not_found", "GameSession not found")
        campaign = db.query(Campaign).filter(Campaign.id == gs.campaign_id).first()
        job = None
        if campaign:
            job = db.query(Job).filter(Job.id == campaign.job_id).first()
        system_preset = (job.system_preset if job else None) or "generic"
        membership = (
            db.query(SessionPlayer)
            .filter(SessionPlayer.game_session_id == session_id, SessionPlayer.user_id == user_id)
            .first()
        )
        character = (
            db.query(CampaignCharacter)
            .filter(CampaignCharacter.id == character_id)
            .first()
        )
        seated = (
            db.query(SessionPlayer)
            .filter(SessionPlayer.game_session_id == session_id)
            .all()
        )
        other_names = []
        party_briefs = []
        for sp in seated:
            if not sp.character_id:
                continue
            other = (
                db.query(CampaignCharacter)
                .filter(CampaignCharacter.id == sp.character_id)
                .first()
            )
            if not other:
                continue
            brief = _sheet_brief(other)
            party_briefs.append(
                {
                    "character_id": other.id,
                    "name": brief.get("name") or other.display_name,
                    "class": brief.get("class"),
                    "level": brief.get("level"),
                    "ability_scores": brief.get("ability_scores") or {},
                    "modifiers": brief.get("modifiers") or {},
                }
            )
            if sp.character_id != character_id and other.display_name:
                other_names.append(other.display_name)
        blueprint = {}
        if campaign and campaign.blueprint_json:
            try:
                blueprint = json.loads(campaign.blueprint_json)
            except json.JSONDecodeError:
                blueprint = {}

        ctx = ToolContext(
            db,
            gs,
            user_id,
            character_id,
            dice_rng=dice_rng,
            book_id=campaign.book_id if campaign else None,
            retrieve_fn=retrieve_fn,
            purpose=purpose,
        )
        state = ctx.state
        resolved_roll = None
        if purpose == "roll_resolution":
            resolved = resolve_roll_call(
                ctx,
                pending_id,
                chosen_skill=chosen_skill,
                chosen_index=chosen_index,
            )
            if not resolved.get("ok"):
                if resolved.get("error") == "needs_choice":
                    raise ActionError("needs_choice", "Choose which check to roll.")
                raise ActionError("not_ready", resolved.get("error") or "No Roll Call is waiting")
            resolved_roll = resolved.get("result")
            state = ctx.state

        retrieved = retrieve_gm_rules(
            book_id=campaign.book_id if campaign else None,
            player_action=player_action,
            scene=state.get("scene") or gs.current_scene or "",
            location=state.get("location") or "",
            character_name=character.display_name if character else "",
            system_preset=system_preset,
            retrieve_fn=retrieve_fn,
        )
        if isinstance(retrieved, dict) and "excerpts" in retrieved:
            rules_excerpts = list(retrieved.get("excerpts") or [])
            rules_evidence = {
                "retrieval_weak": bool(retrieved.get("retrieval_weak")),
                "reason": retrieved.get("reason"),
                "scores": list(retrieved.get("scores") or []),
                "instruction": retrieved.get("instruction") or "",
            }
            if "decision" in retrieved:
                rules_evidence["decision"] = retrieved.get("decision")
        else:
            rules_excerpts = list(retrieved or [])
            rules_evidence = {
                "retrieval_weak": False,
                "reason": None,
                "scores": [
                    item.get("score")
                    for item in rules_excerpts
                    if isinstance(item, dict)
                ],
                "instruction": "",
            }
        blueprint_brief = build_blueprint_brief(
            blueprint,
            state,
            load_manuscript_text(campaign),
            mode=purpose,
        )
        briefs = ranked_memory_briefs(
            campaign_id=gs.campaign_id,
            game_session_id=session_id,
            character_id=character_id,
            player_action=player_action,
            blueprint_brief=blueprint_brief,
            campaign_state=state,
            db=db,
        )
        memories_gm = briefs["memories_gm"]
        memories_player = briefs["memories_player"]
        context = {
            "purpose": purpose,
            "player_action": player_action,
            "actor_user_id": user_id,
            "actor_character_id": character_id,
            "character_name": character.display_name if character else "",
            "actor_sheet": _sheet_brief(character),
            "party": party_briefs,
            "system_preset": system_preset,
            "role": membership.role if membership else "player",
            "campaign_state": state,
            "blueprint": blueprint,
            "session_status": gs.status,
            "book_id": campaign.book_id if campaign else None,
            "rules_excerpts": rules_excerpts,
            "rules_evidence": rules_evidence,
            "resolved_roll": resolved_roll,
            "combat_policy": combat_policy_for_turn(
                purpose=purpose,
                player_action=player_action,
                state=state,
                resolved_roll=resolved_roll,
            ),
            # Ranked Memory Brief under GM scopes, including others' private knowledge
            "memories_gm": memories_gm,
            # Ranked Memory Brief under this Character's scopes
            "memories_player": memories_player,
            "blueprint_brief": blueprint_brief,
        }
        brief_meta = brief_turn_metadata(context["blueprint_brief"])
        try:
            turn = llm.complete_turn(context)
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "gm_llm_failed request_id=%s session_id=%s err=%s",
                request_id,
                session_id,
                exc,
            )
            from services.play.gm.mock_llm import LLMTurn

            turn = LLMTurn(
                tool_calls=[],
                narration=(
                    "The weave flickers and the Game Master loses the thread for a moment. "
                    "Describe your action again when you are ready."
                ),
            )
        turn = _run_tool_loop(llm, ctx, context, turn, request_id, session_id)

        narration = (turn.narration or "").strip()
        speaker = getattr(turn, "speaker", None) or "gm"
        voice_direction = getattr(turn, "voice_direction", None)
        combat_gated = any(_is_combat_gate(tr) for tr in ctx.tool_results) and not (
            combat_is_active(ctx.state)
        )
        if (combat_gated or _needs_table_narration(narration, bool(ctx.tool_results))) and hasattr(
            llm, "narrate_after_tools"
        ):
            follow = llm.narrate_after_tools(
                {**context, "pending_narration": turn.narration, "campaign_state": ctx.state},
                ctx.tool_results,
            )
            if follow and (
                combat_gated
                or has_wait_meta(narration)
                or len(follow.strip()) >= len(narration)
            ):
                narration = follow.strip()
                if getattr(llm, "last_speaker", None):
                    speaker = llm.last_speaker
                if getattr(llm, "last_voice_direction", None) is not None:
                    voice_direction = llm.last_voice_direction
        if not narration:
            narration = "The moment hangs in the air."

        # Scrub every GM-visible private row, including ones older than the
        # chronological window that ranking can now put in the brief.
        private_all = list_character_private_candidates(
            campaign_id=gs.campaign_id,
            game_session_id=session_id,
            db=db,
        )
        # Table-wide narration must not auto-reveal character-private knowledge
        table_narration = scrub_table_narration(narration, private_all)
        table_narration = scrub_unsolicited_pc_actions(
            table_narration,
            actor_name=character.display_name if character else None,
            other_names=other_names,
            player_action=player_action,
        )
        table_narration = scrub_dice_totals_from_narration(
            table_narration, purpose=purpose
        )
        retrieval_weak = turn_evidence_is_weak(rules_evidence, ctx.tool_results)
        table_narration = scrub_gm_secrets(table_narration, context.get("blueprint_brief"))
        table_narration = withhold_unconfirmed_book_rules(
            table_narration,
            retrieval_weak=retrieval_weak,
        )
        pending = ctx.state.get("pending_check") if isinstance(ctx.state, dict) else None
        if isinstance(pending, dict) and pending:
            job_lang = (job.language if job else None) or "en"
            table_narration = ensure_spoken_roll_call(
                table_narration,
                pending,
                character_name=character.display_name if character else "",
                language=job_lang,
                retrieval_weak=retrieval_weak,
            )

        tool_validation = redact_private_text(
            summarize_tool_validation(ctx.tool_results),
            private_all,
        )
        dc_source = mechanical_dc_source(pending, resolved_roll)
        retrieval = project_retrieval_correlation(
            opening_excerpts=rules_excerpts,
            opening_weak=bool(rules_evidence.get("retrieval_weak")),
            opening_reason=rules_evidence.get("reason"),
            tool_results=ctx.tool_results,
            turn_retrieval_weak=retrieval_weak,
        )
        book_id = campaign.book_id if campaign else None
        for record in retrieval["retrievals"]:
            emit_correlated_retrieval(request_id, book_id, record)
        # Logs, tool echoes, notes, and events are not a second copy of private text.
        # The acting character may still see their own private tool result.
        observability = redact_private_text(
            build_turn_trace(
                request_id=request_id,
                purpose=purpose,
                llm=llm,
                brief_meta=brief_meta,
                tool_validation=tool_validation,
                include_rules_context=True,
                retrieval=retrieval,
                dc_source=dc_source,
            ),
            private_all,
        )
        foreign_private = [
            mem for mem in private_all if mem.get("character_id") != character_id
        ]
        ctx.tool_results = redact_private_text(ctx.tool_results, foreign_private)
        if isinstance(ctx.state, dict) and isinstance(ctx.state.get("notes"), list):
            ctx.state["notes"] = redact_private_text(ctx.state["notes"], private_all)

        logger.info(
            "gm_turn request_id=%s session_id=%s actor_user_id=%s provider=%s model=%s "
            "latency_ms=%s tools=%s purpose=%s brief_version=%s brief_sha256=%s "
            "brief_chars=%s brief_token_estimate=%s tool_validation=%s "
            "prompt_version=%s memory_brief_version=%s rules_context_version=%s "
            "prompt_tokens=%s completion_tokens=%s dc_source=%s",
            request_id,
            session_id,
            user_id,
            observability.get("provider"),
            observability.get("model"),
            observability.get("latency_ms"),
            len(ctx.tool_results),
            purpose,
            brief_meta["brief_version"],
            brief_meta["brief_sha256"],
            brief_meta["brief_chars"],
            brief_meta["brief_token_estimate"],
            _format_tool_validation(tool_validation),
            observability.get("prompt_version"),
            observability.get("memory_brief_version"),
            observability.get("rules_context_version"),
            observability.get("prompt_tokens"),
            observability.get("completion_tokens"),
            observability.get("dc_source"),
        )

        ctx.append_event(
            "gm_narration",
            {
                "text": table_narration,
                "player_action": player_action,
                "observability": project_turn_trace(observability),
            },
        )
        _redact_stored_events(ctx, private_all)

        ctx.persist_state(bump_version=True)
        envelopes = [event_to_envelope(ev) for ev in ctx._pending_publish]
        db.commit()
        for envelope in envelopes:
            hub_module.default_hub.publish(session_id, envelope)

        # Narration + state are already public. TTS is best-effort after that.
        llm_ms = observability.get("latency_ms")
        observability["llm_ms"] = llm_ms
        audio_dict = None
        audio_pending = False
        if speak:
            import os
            import threading

            from services.play.gm.voice_out import render_and_publish_audio

            defer = os.getenv("VOICE_TTS_ASYNC", "").strip().lower() in {
                "1",
                "true",
                "yes",
            }

            def _tts_job():
                try:
                    return render_and_publish_audio(
                        session_id=session_id,
                        actor_id=user_id,
                        text=table_narration,
                        speaker=speaker,
                        voice_direction=voice_direction,
                        tts=tts,
                    )
                except Exception:
                    logger.exception(
                        "GM TTS failed request_id=%s session_id=%s",
                        request_id,
                        session_id,
                    )
                    return None

            if defer:
                audio_pending = True

                def _bg():
                    result = _tts_job()
                    if result:
                        logger.info(
                            "gm_tts_async request_id=%s session_id=%s tts_ms=%s audio_bytes=%s has_url=%s",
                            request_id,
                            session_id,
                            result.get("tts_ms"),
                            result.get("audio_bytes"),
                            bool(result.get("audio_url")),
                        )

                threading.Thread(target=_bg, daemon=True).start()
            else:
                audio_dict = _tts_job()
                if audio_dict:
                    observability["tts_ms"] = audio_dict.get("tts_ms")
                    observability["audio_bytes"] = audio_dict.get("audio_bytes")

        db.refresh(gs)
        return {
            "narration": table_narration,
            "state": load_state(gs.state_json),
            "state_version": gs.state_version,
            "events": ctx.events_out,
            "tool_results": ctx.tool_results,
            "rules_excerpts": rules_excerpts,
            "observability": project_turn_trace(observability),
            "memories_player": memories_player,
            "audio": audio_dict,
            "audio_pending": audio_pending,
            "actor_user_id": user_id,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        reset_retrieval_request_id(retrieval_token)
        db.close()
