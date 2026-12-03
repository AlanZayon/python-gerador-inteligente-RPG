"""Memory Brief Gold Set: lexical baseline on versioned fixtures.

Probes name expected Memory Entry ids. The evaluator applies the production
GM and Character scope rules, then calls production Memory Brief selection
on the uncapped candidate pool. Precision@k is the fraction of the top k
selected ids that were expected, denominator k. Recall is the fraction of
expected ids present in that top k. k is 5 and the production Brief cap.

No embedding ranker. Vectors are not computed here.
"""

from __future__ import annotations

import json
from pathlib import Path

from services.play.memory import (
    DEFAULT_MEMORY_BRIEF_LIMIT,
    _visible_to_character,
    _visible_to_gm,
    select_memory_brief,
)

_FIXTURE = Path(__file__).with_name("memory_brief_gold_set.json")
_AT_5 = 5


class _ScopeRow:
    """Attribute view so production scope checks can run on fixture dicts."""

    __slots__ = ("scope", "game_session_id", "character_id")

    def __init__(self, entry: dict):
        self.scope = entry.get("scope")
        self.game_session_id = entry.get("game_session_id")
        self.character_id = entry.get("character_id")


def load_memory_brief_gold_set(path: Path | None = None) -> dict:
    fixture = path or _FIXTURE
    return json.loads(Path(fixture).read_text(encoding="utf-8"))


def _allowed(
    entry: dict,
    *,
    audience: str,
    game_session_id: str | None,
    character_id: str | None,
) -> bool:
    row = _ScopeRow(entry)
    if audience == "gm":
        return _visible_to_gm(row, game_session_id)
    if audience == "character":
        return _visible_to_character(row, game_session_id, character_id)
    raise ValueError(f"audience must be gm or character, got {audience!r}")


def _precision_at_k(selected_ids: list[str], expected_ids: list[str], k: int) -> float | None:
    if not expected_ids:
        return None
    relevant = set(expected_ids)
    hits = sum(1 for entry_id in selected_ids[:k] if entry_id in relevant)
    return hits / k


def _recall_at_k(selected_ids: list[str], expected_ids: list[str], k: int) -> float | None:
    if not expected_ids:
        return None
    relevant = set(expected_ids)
    hits = sum(1 for entry_id in selected_ids[:k] if entry_id in relevant)
    return hits / len(relevant)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def evaluate_memory_brief_gold_set(*, path: Path | None = None) -> dict:
    """Score production lexical Memory Brief selection on the gold fixture.

    The pool is the uncapped fixture list after scope filtering. Ranking is
    select_memory_brief at the production Brief cap.
    """
    gold = load_memory_brief_gold_set(path)
    entries = list(gold.get("entries") or [])
    default_session = gold.get("game_session_id")
    limit = DEFAULT_MEMORY_BRIEF_LIMIT
    cases: list[dict] = []

    for probe in gold.get("probes") or []:
        audience = probe.get("audience") or "gm"
        character_id = probe.get("character_id")
        game_session_id = probe.get("game_session_id", default_session)
        candidates = [
            entry
            for entry in entries
            if _allowed(
                entry,
                audience=audience,
                game_session_id=game_session_id,
                character_id=character_id,
            )
        ]
        selected = select_memory_brief(
            candidates,
            player_action=probe.get("player_action") or "",
            blueprint_brief=probe.get("blueprint_brief"),
            campaign_state=probe.get("campaign_state"),
            limit=limit,
        )
        selected_ids = [str(entry.get("id") or "") for entry in selected]
        expected_ids = [str(entry_id) for entry_id in probe.get("expected_ids") or []]
        forbidden = {str(entry_id) for entry_id in probe.get("forbidden_ids") or []}
        cases.append(
            {
                "id": probe.get("id"),
                "category": probe.get("category"),
                "audience": audience,
                "selected_ids": selected_ids,
                "precision_at_5": _precision_at_k(selected_ids, expected_ids, _AT_5),
                "precision_at_12": _precision_at_k(selected_ids, expected_ids, limit),
                "recall_at_5": _recall_at_k(selected_ids, expected_ids, _AT_5),
                "recall_at_12": _recall_at_k(selected_ids, expected_ids, limit),
                "forbidden_ids_in_brief": [
                    entry_id for entry_id in selected_ids if entry_id in forbidden
                ],
            }
        )

    return {
        "pool": "uncapped",
        "brief_limit": limit,
        "precision_at_5": _mean(
            [case["precision_at_5"] for case in cases if case["precision_at_5"] is not None]
        ),
        "precision_at_12": _mean(
            [case["precision_at_12"] for case in cases if case["precision_at_12"] is not None]
        ),
        "recall_at_5": _mean(
            [case["recall_at_5"] for case in cases if case["recall_at_5"] is not None]
        ),
        "recall_at_12": _mean(
            [case["recall_at_12"] for case in cases if case["recall_at_12"] is not None]
        ),
        "cases": cases,
    }
