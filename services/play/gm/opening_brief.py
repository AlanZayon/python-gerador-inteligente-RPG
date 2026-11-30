"""Opening overview and hook, projected from the Blueprint Brief builder."""

from __future__ import annotations

from typing import Any

from services.play.gm.blueprint_brief import build_blueprint_brief


def build_opening_brief(
    blueprint: dict[str, Any] | None,
    manuscript: str | None = None,
) -> dict[str, str]:
    """Return title, tone, overview, and start_hook for session opening.

    This is the session-opening mode of the Blueprint Brief, not a second
    play-context pipeline.
    """
    brief = build_blueprint_brief(
        blueprint,
        {},
        manuscript,
        mode="session_opening",
    )
    campaign = brief.get("campaign") or {}
    opening = brief.get("opening") or {}
    title = (campaign.get("title") or "").strip() or "the adventure"
    overview = (opening.get("overview") or "").strip()
    start_hook = (opening.get("start_hook") or "").strip()
    if not overview:
        overview = f"Trouble gathers around {title}."
    if not start_hook:
        start_hook = overview
    return {
        "title": title,
        "tone": (campaign.get("tone") or "").strip(),
        "overview": overview,
        "start_hook": start_hook,
    }
