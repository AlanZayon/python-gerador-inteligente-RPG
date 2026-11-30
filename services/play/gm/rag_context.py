"""Scoped rulebook retrieval for GameMasterRuntime (not full-book injection)."""

from __future__ import annotations

import logging
from typing import Any, Callable

from services.rag.retrieval import mechanics_query_for_preset

logger = logging.getLogger(__name__)

RetrieveFn = Callable[..., list[dict]]

_LORE_QUERY = (
    "Setting and lore: named locations, factions, creatures, history, culture, "
    "and landmarks."
)
_ENTITY_QUERY = (
    "Named entity: NPC, faction, creature, location, or organization identity "
    "and relationships."
)
_PROCEDURE_QUERY = (
    "Procedure: ordered steps to resolve the action, including checks, "
    "initiative, attack, and damage when relevant."
)

# Matched against the player's words, before the template is applied.
_LORE_MARKERS = (
    "history",
    "história",
    "historia",
    "lore",
    "legend",
    "lenda",
    "myth",
    "folklore",
    "culture",
    "cultura",
    "geography",
    "geografia",
    "what happened",
    "o que aconteceu",
    "setting of",
    "the setting",
    "cenário",
    "cenario",
)
_ENTITY_MARKERS = (
    "who is",
    "who are",
    "who's",
    "who leads",
    "who rules",
    "quem é",
    "quem e",
    "what npc",
    "which npc",
    "which faction",
)
_PROCEDURE_MARKERS = (
    "how do i",
    "how do we",
    "how to",
    "how does",
    "what do i roll",
    "what should i roll",
    "step by step",
    "steps to",
    "procedure",
    "walk me through",
    "como faço",
    "como faco",
    "como rolar",
    "passo a passo",
    "procedimento",
)


def _has_marker(text: str, marker: str) -> bool:
    start = 0
    while True:
        found = text.find(marker, start)
        if found < 0:
            return False
        before = text[found - 1] if found else " "
        after_at = found + len(marker)
        after = text[after_at] if after_at < len(text) else " "
        if not before.isalpha() and not after.isalpha():
            return True
        start = found + 1


def classify_play_intent(text: str) -> str:
    """Deterministic intent for a play ask. No LLM expansion."""
    lower = (text or "").lower()
    if any(_has_marker(lower, marker) for marker in _LORE_MARKERS):
        return "lore"
    if any(_has_marker(lower, marker) for marker in _ENTITY_MARKERS):
        return "entity"
    if any(_has_marker(lower, marker) for marker in _PROCEDURE_MARKERS):
        return "procedure"
    return "mechanics"


def _normalize_excerpts(chunks: list[dict], top_k: int) -> list[dict[str, Any]]:
    excerpts: list[dict[str, Any]] = []
    for chunk in (chunks or [])[:top_k]:
        text = (chunk.get("text") or chunk.get("content") or "").strip()
        if not text:
            continue
        excerpts.append(
            {
                "text": text[:1200],
                "score": chunk.get("score"),
                "chunk_id": chunk.get("id") or chunk.get("chunk_id"),
            }
        )
    return excerpts


def build_gm_query(
    player_action: str,
    scene: str = "",
    location: str = "",
    character_name: str = "",
    system_preset: str | None = None,
) -> str:
    action = (player_action or "").strip()
    category = classify_play_intent(action)
    if category == "lore":
        parts = [_LORE_QUERY]
    elif category == "entity":
        parts = [_ENTITY_QUERY]
    elif category == "procedure":
        parts = [_PROCEDURE_QUERY]
    else:
        lower = action.lower()
        combatish = any(
            kw in lower
            for kw in (
                "attack",
                "combat",
                "fight",
                "initiative",
                "strike",
                "shoot",
                "damage",
                "hit",
                "ataque",
                "combate",
                "luta",
                "iniciativa",
                "dano",
                "ferir",
                "golpe",
            )
        )
        parts = [
            mechanics_query_for_preset(system_preset),
            "RPG rules, checks, difficulty, and when to call for a roll.",
        ]
        if combatish:
            parts.append(
                "combat initiative attack damage defense armor hit points "
                "conditions wounds turn order"
            )
    parts.append(f"Player action: {action[:300]}")
    if scene:
        parts.append(f"Current scene: {scene}")
    if location:
        parts.append(f"Location: {location}")
    if character_name:
        parts.append(f"Acting character: {character_name}")
    return " ".join(parts)


def _default_retrieve(
    *,
    book_id: str,
    query: str,
    top_k: int = 4,
    category: str | None = None,
    **_,
):
    from services.rag.typed_retrieval import retrieve_typed

    outcome = retrieve_typed(book_id, query, top_k, category=category)
    return outcome["results"]


def retrieve_gm_rules(
    *,
    book_id: str | None,
    player_action: str,
    scene: str = "",
    location: str = "",
    character_name: str = "",
    system_preset: str | None = None,
    top_k: int = 4,
    retrieve_fn: RetrieveFn | None = None,
) -> list[dict[str, Any]]:
    """Return a small set of rulebook excerpts for the current beat."""
    if not book_id:
        return []

    query = build_gm_query(
        player_action,
        scene=scene,
        location=location,
        character_name=character_name,
        system_preset=system_preset,
    )
    return lookup_rule_excerpts(
        book_id=book_id,
        query=query,
        top_k=top_k,
        retrieve_fn=retrieve_fn,
        category=classify_play_intent(player_action),
    )


def lookup_rule_excerpts(
    *,
    book_id: str | None,
    query: str,
    top_k: int = 4,
    retrieve_fn: RetrieveFn | None = None,
    category: str | None = None,
    system_preset: str | None = None,
) -> list[dict[str, Any]]:
    """Search the BookIndex with an explicit query (GM Tool lookup_rules)."""
    if not book_id:
        return []
    k = max(1, min(int(top_k or 4), 4))
    raw = (query or "").strip()
    if category is None:
        if not raw:
            q = "RPG game mechanics checks difficulty"
            intent = "mechanics"
        else:
            intent = classify_play_intent(raw)
            q = build_gm_query(raw, system_preset=system_preset)
    else:
        intent = category
        q = raw or "RPG game mechanics checks difficulty"
    fn = retrieve_fn or _default_retrieve
    try:
        chunks = fn(book_id=book_id, query=q, top_k=k, category=intent) or []
    except Exception as exc:  # noqa: BLE001
        logger.info("GM RAG retrieve skipped: %s", exc)
        return []
    return _normalize_excerpts(chunks, k)
