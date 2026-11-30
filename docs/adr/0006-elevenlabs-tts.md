# ElevenLabs for Game Master TTS

TTS for live play uses ElevenLabs `eleven_v3` via the official Python SDK (`text_to_speech.convert`). 9router remains the LLM and STT gateway. Optional 9router TTS stays available as `VOICE_TTS_PROVIDER=9router`.

The Game Master Runtime never imports the ElevenLabs SDK. Flow:

```text
GameMasterRuntime
  → persist Campaign State + gm_narration (published immediately)
  → VoiceDirector
  → TextToSpeechProvider (ElevenLabsTTSProvider)
  → optional S3/R2 upload → audio_url
  → gm_audio WebSocket broadcast (prefer URL over base64)
```

ElevenLabs is performance only. A TTS failure leaves table text and Campaign State intact.

Audio transport: prefer a short presigned `audio_url` on `gm_audio` / HTTP `audio` when `VOICE_AUDIO_UPLOAD=1` and S3/R2 is configured. Base64 remains the default local/mock path. Set `VOICE_TTS_ASYNC=1` to synthesize in a background thread after narration is already on the wire.

## Why not the TTS WebSocket for v3

Official realtime TTS WebSocket (`/v1/text-to-speech/{voice_id}/stream-input`) does not support `eleven_v3`. Future streaming should use HTTP `POST /v1/text-to-speech/{voice_id}/stream` (`text_to_speech.stream`) after the MVP complete-audio path. Text-to-Dialogue is a separate API (`POST /v1/text-to-dialogue`) and is stubbed only.
