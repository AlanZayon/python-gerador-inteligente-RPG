# Play reliability

Deepen mechanical authority under the GM Runtime without reopening ADRs 0005–0008 (except a short ADR 0006 note if audio moves to URL). Scope from `.scratch/play-test-diagnosis/diagnostico-testes-reais.md`.

## Notes

- Macro architecture stays: Job → Campaign, Blueprint vs Campaign State, Roll Call, light combat tracker, Voice Director.
- Mechanical profiles by `system_preset`; `dnd5e` first (skill→ability, DC 10/15/20). Other presets: soft validation only.
- Execution order: 01 → 06.

## Decisions so far

- Keep ADR 0008 (no full rules DSL); thicken tools + preset normalize instead.
- Audio: narration first, TTS async (`VOICE_TTS_ASYNC`), serve via short URL not base64 on WS.
- Issues 01–06 implemented 2026-11-18.

## Fog

- How far non-dnd5e presets go beyond soft validation (later).
- Whether Play gets a dedicated Vue route vs layout mode only (issue 06 picks layout mode).
