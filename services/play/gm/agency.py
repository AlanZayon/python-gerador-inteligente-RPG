"""Player-agency helpers — GM must not invent unrequested PC voluntary acts."""

from __future__ import annotations

import re


_VOLUNTARY = re.compile(
    r"\b(draws?|charges?|attacks?|casts?|sneaks?|opens?|closes?|says?|shouts?|"
    r"runs?|flees?|strikes?|fires?|shoots?|grabs?|takes?|decides?|chooses?)\b",
    re.I,
)

# Strip mechanical dice callouts from table narration (UI owns last_dice).
_DICE_TOTAL_RE = re.compile(
    r"(?i)\b("
    r"(?:rolled?|rolls?|rolling|resultado|total|dice settle(?:s|d)? on|settles on|"
    r"com o resultado de|with a (?:result|total) of)\s+"
    r"(?:of\s+|de\s+)?\d{1,3}"
    r"|(?:d20|d12|d10|d8|d6|d4)\s*(?:(?:of|=)\s*)?\d{1,3}"
    r"|DC\s*\d{1,2}|CD\s*\d{1,2}"
    r")\b"
)


def scrub_dice_totals_from_narration(narration: str, *, purpose: str | None = None) -> str:
    """Remove explicit totals/DC from roll-resolution table speech."""
    text = (narration or "").strip()
    if not text or purpose != "roll_resolution":
        return text
    cleaned = _DICE_TOTAL_RE.sub("", text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned).strip()
    return cleaned or text


def scrub_unsolicited_pc_actions(
    narration: str,
    *,
    actor_name: str | None,
    other_names: list[str],
    player_action: str,
) -> str:
    """Drop sentences that attribute voluntary acts to other PCs not in the action text."""
    text = (narration or "").strip()
    if not text or not other_names:
        return text

    action_l = (player_action or "").lower()
    actor_l = (actor_name or "").lower()
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        s = sentence.strip()
        if not s:
            continue
        lower = s.lower()
        drop = False
        for name in other_names:
            n = (name or "").strip()
            if not n:
                continue
            nl = n.lower()
            if nl in action_l:
                continue
            if nl == actor_l:
                continue
            if nl in lower and _VOLUNTARY.search(lower):
                drop = True
                break
        if not drop:
            kept.append(s)
    if kept:
        return " ".join(kept)
    return "The table waits for the others to declare their own actions."
