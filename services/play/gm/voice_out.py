"""GM → VoiceDirector seam. Does not import the ElevenLabs SDK."""

from __future__ import annotations

import base64
import logging
import os
import time
from typing import Any

from services.voice.director import build_voice_director
from services.voice.models import Narration, VoiceDirection

logger = logging.getLogger(__name__)


def synthesize_table_audio(
    *,
    text: str,
    speaker: str = "gm",
    voice_direction: VoiceDirection | None = None,
    tts: Any | None = None,
) -> dict | None:
    director = build_voice_director(tts)
    result = director.render(
        Narration(
            text=text,
            speaker=speaker or "gm",
            voice_direction=voice_direction,
        )
    )
    return result.to_dict() if result else None


def attach_audio_url(audio_dict: dict | None) -> dict | None:
    """Prefer a short S3/R2 URL; keep base64 as fallback when upload is unavailable."""
    if not audio_dict:
        return None
    out = dict(audio_dict)
    raw_b64 = out.get("data_base64") or ""
    content_type = out.get("content_type") or "audio/mpeg"
    # Opt-in: avoid blocking local/tests when S3 creds exist but network is slow.
    upload_enabled = os.getenv("VOICE_AUDIO_UPLOAD", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if raw_b64 and upload_enabled:
        try:
            from services.s3_storage import s3_configured, upload_bytes_to_s3

            if not s3_configured():
                return out
            raw = base64.b64decode(raw_b64)
            ext = "mp3"
            if "ogg" in content_type:
                ext = "ogg"
            elif "wav" in content_type:
                ext = "wav"
            elif "webm" in content_type:
                ext = "webm"
            uploaded = upload_bytes_to_s3(
                raw, prefix="play-audio", content_type=content_type, ext=ext
            )
            if uploaded and uploaded.get("file_url"):
                out["audio_url"] = uploaded["file_url"]
                out["s3_key"] = uploaded.get("s3_key")
                # Drop base64 from wire payloads when URL exists (WS-friendly).
                if os.getenv("VOICE_AUDIO_KEEP_BASE64", "").strip().lower() not in {
                    "1",
                    "true",
                    "yes",
                }:
                    out.pop("data_base64", None)
        except Exception:
            logger.exception("audio_upload_failed")
    return out


def gm_audio_envelope(
    *,
    session_id: str,
    actor_id: str | None,
    audio_dict: dict,
    extra_payload: dict | None = None,
) -> dict:
    payload = {
        "content_type": audio_dict.get("content_type"),
        "byte_length": audio_dict.get("byte_length"),
        "for_narration": True,
    }
    if audio_dict.get("audio_url"):
        payload["audio_url"] = audio_dict["audio_url"]
    if audio_dict.get("data_base64"):
        payload["data_base64"] = audio_dict["data_base64"]
    for key in ("provider", "voice_id", "model_id", "speaker", "tts_ms", "audio_bytes"):
        if audio_dict.get(key) is not None:
            payload[key] = audio_dict[key]
    if extra_payload:
        payload.update(extra_payload)
    return {
        "version": 1,
        "type": "gm_audio",
        "session_id": session_id,
        "event_id": None,
        "seq": None,
        "actor_id": actor_id,
        "target_id": None,
        "payload": payload,
        "created_at": None,
    }


def render_and_publish_audio(
    *,
    session_id: str,
    actor_id: str | None,
    text: str,
    speaker: str = "gm",
    voice_direction: VoiceDirection | None = None,
    tts: Any | None = None,
) -> dict | None:
    """Synthesize, optionally upload, publish gm_audio. Returns audio dict for HTTP."""
    t0 = time.perf_counter()
    audio_dict = synthesize_table_audio(
        text=text,
        speaker=speaker,
        voice_direction=voice_direction,
        tts=tts,
    )
    tts_ms = (time.perf_counter() - t0) * 1000.0
    if not audio_dict:
        return None
    if speaker:
        audio_dict["speaker"] = speaker
    audio_dict["tts_ms"] = round(tts_ms, 2)
    audio_dict["audio_bytes"] = audio_dict.get("byte_length")
    audio_dict = attach_audio_url(audio_dict) or audio_dict
    from services.play import hub as hub_module

    hub_module.default_hub.publish(
        session_id,
        gm_audio_envelope(
            session_id=session_id,
            actor_id=actor_id,
            audio_dict=audio_dict,
        ),
    )
    return audio_dict
