# 05: Voice async + URL audio + unlock

**Status:** resolved

**What to build:** Publish narration before TTS; synthesize in background; serve audio via short URL; unlock autoplay in the UI; latency metrics.

**Blocked by:** —

## Acceptance

- [ ] `gm_narration` / state committed before TTS blocks the flight response path (TTS best-effort async or after publish)
- [ ] `gm_audio` carries URL (S3/R2), not required base64 on WS
- [ ] Frontend “Ativar voz” unlock + play from URL
- [ ] Metrics: `llm_ms`, `tts_ms`, `audio_bytes`, `play_error`
- [ ] Short note on ADR 0006 if transport changes

## Target files

- `services/play/gm/runtime.py`
- `services/play/gm/voice_out.py`
- `services/s3_storage.py`
- `docs/adr/0006-elevenlabs-tts.md`
- `pdf-translate-vue/src/pages/LobbyPage.vue`
- `pdf-translate-vue/src/services/campaignApi.js`
