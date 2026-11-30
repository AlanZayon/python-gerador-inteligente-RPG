# 06: Play mobile UI (Lobby vs Play layout)

**Status:** resolved

**What to build:** Touch-first play layout: sticky narration, fixed input+mic, collapsible combat; mic tap-to-toggle without cancel on pointerleave.

**Blocked by:** —

## Acceptance

- [ ] Distinct Lobby vs Play layout modes (same route OK)
- [ ] Mobile play: sticky narration top, input+mic bottom, combat collapsible
- [ ] Mic: tap to toggle; no cancel solely on `pointerleave`
- [ ] Larger tap targets; consistent i18n where touched

## Target files

- `pdf-translate-vue/src/pages/LobbyPage.vue`
- `pdf-translate-vue/src/router/index.js` (only if a play route is added)
