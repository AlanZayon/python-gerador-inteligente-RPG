"""Scoped rulebook retrieval for GameMasterRuntime (not full-book injection)."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable

from services.rag.retrieval import mechanics_query_for_preset

logger = logging.getLogger(__name__)

RetrieveFn = Callable[..., list[dict] | dict]

WEAK_EVIDENCE_INSTRUCTION = (
    "Book evidence is insufficient to confirm specific rules. "
    "Do not assert specific book rules as confirmed fact. "
    "You may retry lookup_rules within the existing tool-round limit. "
    "Otherwise admit the insufficiency or ask for clarification. "
    "If you use a preset fallback, label it explicitly as a preset, not as a book rule. "
    "Atmospheric narration without book-fact claims is allowed."
)

_SUPPORTED_EVIDENCE_INSTRUCTION = (
    "Scores are uncalibrated. Do not assert a specific book rule as fact "
    "without support in these excerpts."
)

_BOOK_FACT_SENTENCE = re.compile(
    r"\b(?:the book|the rulebook|the rules|o livro|as regras)\b"
    r".{0,180}?\b(?:confirm|say|state|require|set|specify|establish|"
    r"afirma|confirma|diz|estabelece|exige)\w*"
    r"|"
    r"\b(?:according to|per)\s+the\s+(?:book|rulebook|rules)\b",
    re.IGNORECASE,
)

# A number tied to DC/CD, a dice formula, or an "attacks use…" procedure.
# Atmospheric prose without those shapes is left alone.
_SPECIFIC_RULE_SENTENCE = re.compile(
    r"\b(?:DC|CD)s?\b(?:\W+\w+){0,8}\W+\d+\b"
    r"|"
    r"\b\d+\s*(?:DC|CD)s?\b"
    r"|"
    r"\b\d*d\d+\b"
    r"|"
    r"\battacks?\s+use\b"
    r"|"
    r"\battack\s+rolls?\s+(?:use|add|are)\b"
    r"|"
    r"\bataques?\s+usam\b",
    re.IGNORECASE,
)

_HONEST_RULE_LABEL = re.compile(
    r"preset scale|not a book rule|not confirmed by the book|"
    r"escala predefinida|n[aã]o uma regra do livro|n[aã]o (?:est[aá] )?confirmado pelo livro",
    re.IGNORECASE,
)

_INSUFFICIENT_ADMISSION = "The book does not give enough to confirm that rule."


def turn_evidence_is_weak(rules_evidence: dict | None, tool_results: list | None) -> bool:
    """Whether narration must not state a specific rule as fact.

    A supported opening stands: a later weak lookup does not erase it.
    One non-weak lookup can support an otherwise weak opening.
    That lookup does not clear a different lookup that came back weak.
    """
    strong_lookup = False
    weak_lookup = False
    for item in tool_results or []:
        if not isinstance(item, dict) or item.get("name") != "lookup_rules":
            continue
        inner = (item.get("result") or {}).get("result")
        if not isinstance(inner, dict) or "retrieval_weak" not in inner:
            continue
        if inner.get("retrieval_weak"):
            weak_lookup = True
        else:
            strong_lookup = True
    if not (rules_evidence or {}).get("retrieval_weak"):
        return False
    if strong_lookup and not weak_lookup:
        return False
    return True


def _sentence_asserts_unconfirmed_rule(sentence: str) -> bool:
    if _HONEST_RULE_LABEL.search(sentence):
        return False
    return bool(
        _BOOK_FACT_SENTENCE.search(sentence) or _SPECIFIC_RULE_SENTENCE.search(sentence)
    )


def withhold_unconfirmed_book_rules(narration: str, *, retrieval_weak: bool) -> str:
    """Drop sentences that state a specific book rule as fact when evidence is weak."""
    text = (narration or "").strip()
    if not retrieval_weak or not text:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    kept = [
        sentence
        for sentence in sentences
        if sentence and not _sentence_asserts_unconfirmed_rule(sentence)
    ]
    cleaned = " ".join(kept).strip()
    if cleaned:
        return cleaned
    return _INSUFFICIENT_ADMISSION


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
        if not isinstance(chunk, dict):
            continue
        text = (chunk.get("text") or chunk.get("content") or "").strip()
        if not text:
            continue
        excerpt = {
            "text": text[:1200],
            "score": chunk.get("score"),
            "chunk_id": chunk.get("id") or chunk.get("chunk_id"),
        }
        if "page_start" in chunk:
            excerpt["page_start"] = chunk.get("page_start")
        if "page_end" in chunk:
            excerpt["page_end"] = chunk.get("page_end")
        excerpts.append(excerpt)
    return excerpts


def _is_stub_score(score: Any) -> bool:
    if score is None:
        return False
    try:
        return float(score) == 0.0
    except (TypeError, ValueError):
        return False


def _decision_config(raw: Any) -> dict[str, Any] | None:
    """Copy the typed retrieval decision. Do not invent a floor."""
    if not isinstance(raw, dict):
        return None
    decision = raw.get("decision")
    if not isinstance(decision, dict):
        return None
    return {
        "top_k": decision.get("top_k"),
        "score_floor": decision.get("score_floor"),
        "floor_configured": decision.get("floor_configured"),
        "floor_calibrated": decision.get("floor_calibrated"),
    }


def _outcome(
    excerpts: list[dict[str, Any]],
    *,
    retrieval_weak: bool,
    reason: str | None,
    decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "excerpts": excerpts,
        "retrieval_weak": retrieval_weak,
        "reason": reason,
        "scores": [excerpt.get("score") for excerpt in excerpts],
        "instruction": (
            WEAK_EVIDENCE_INSTRUCTION if retrieval_weak else _SUPPORTED_EVIDENCE_INSTRUCTION
        ),
    }
    if decision is not None:
        payload["decision"] = decision
    return payload


def _no_index_outcome() -> dict[str, Any]:
    return _outcome([], retrieval_weak=True, reason="no_index")


def _interpret_retrieval(raw: Any, top_k: int) -> dict[str, Any]:
    """Accept a typed retrieval dict or a legacy excerpt list."""
    if isinstance(raw, dict) and "retrieval_weak" in raw:
        excerpts = _normalize_excerpts(raw.get("results") or [], top_k)
        reason = raw.get("reason")
        return _outcome(
            excerpts,
            retrieval_weak=bool(raw.get("retrieval_weak")),
            reason=str(reason) if reason else None,
            decision=_decision_config(raw),
        )
    chunks = raw if isinstance(raw, list) else []
    excerpts = _normalize_excerpts(chunks, top_k)
    if not excerpts:
        return _outcome([], retrieval_weak=True, reason="empty")
    if all(_is_stub_score(excerpt.get("score")) for excerpt in excerpts):
        return _outcome(excerpts, retrieval_weak=True, reason="stub_scores")
    return _outcome(excerpts, retrieval_weak=False, reason=None)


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

    return retrieve_typed(book_id, query, top_k=top_k, category=category)


def _play_retrieval(
    *,
    book_id: str | None,
    query: str,
    top_k: int = 4,
    retrieve_fn: RetrieveFn | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    if not book_id:
        return _no_index_outcome()
    k = max(1, min(int(top_k or 4), 4))
    q = (query or "").strip() or "RPG game mechanics checks difficulty"
    fn = retrieve_fn or _default_retrieve
    try:
        raw = fn(book_id=book_id, query=q, top_k=k, category=category)
    except Exception as exc:  # noqa: BLE001
        logger.info("GM RAG retrieve skipped: %s", exc)
        return _outcome([], retrieval_weak=True, reason="retrieve_error")
    if raw is None:
        return _outcome([], retrieval_weak=True, reason="empty")
    return _interpret_retrieval(raw, k)


# Prompt Version for the play rules context builder. Bump when query assembly changes.
# Excerpt text and the query string are not Turn Trace fields.
RULES_CONTEXT_VERSION = "1"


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
) -> dict[str, Any]:
    """Return excerpts plus Retrieval Weak for the current beat."""
    query = build_gm_query(
        player_action,
        scene=scene,
        location=location,
        character_name=character_name,
        system_preset=system_preset,
    )
    return _play_retrieval(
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
    return lookup_rules_outcome(
        book_id=book_id,
        query=query,
        top_k=top_k,
        retrieve_fn=retrieve_fn,
        category=category,
        system_preset=system_preset,
    )["excerpts"]


def lookup_rules_outcome(
    *,
    book_id: str | None,
    query: str,
    top_k: int = 4,
    retrieve_fn: RetrieveFn | None = None,
    category: str | None = None,
    system_preset: str | None = None,
) -> dict[str, Any]:
    """Typed lookup_rules retrieval, including Retrieval Weak.

    An explicit tool query is shaped with the same intent template as a play
    turn unless the caller already chose a category and a finished query.
    """
    raw = (query or "").strip()
    if category is None:
        if not raw:
            intent = "mechanics"
            shaped = "RPG game mechanics checks difficulty"
        else:
            intent = classify_play_intent(raw)
            shaped = build_gm_query(raw, system_preset=system_preset)
    else:
        intent = category
        shaped = raw or "RPG game mechanics checks difficulty"
    return _play_retrieval(
        book_id=book_id,
        query=shaped,
        top_k=top_k,
        retrieve_fn=retrieve_fn,
        category=intent,
    )
