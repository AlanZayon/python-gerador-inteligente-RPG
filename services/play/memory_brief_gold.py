"""Memory Brief Gold Set: lexical baseline on versioned fixtures.

Probes name expected Memory Entry ids. The evaluator applies the production
GM and Character scope rules, then calls production Memory Brief selection
on the uncapped candidate pool. Precision@k is the fraction of the top k
selected ids that were expected, denominator k. Recall is the fraction of
expected ids present in that top k. k is 5 and the production Brief cap.

`rank_memory_brief_by_embedding` is evaluation-only. It embeds Memory Entry
body text, not kind or scope, and ranks by inner-product similarity. Recency
then id break ties. `compare_memory_brief_gold_rankers` scores that ranker
against production selection on the uncapped pool and on chronological
top-50 and gold-only ablations, and records latency. Fixture vectors stand
in for the local embedding helper. Nothing here is used by play or opening,
and vectors are not stored.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from services.play.memory import (
    DEFAULT_MEMORY_BRIEF_LIMIT,
    _blueprint_entity_names,
    _created_at_sort_key,
    _state_name_texts,
    _visible_to_character,
    _visible_to_gm,
    select_memory_brief,
)

_FIXTURE = Path(__file__).with_name("memory_brief_gold_set.json")
_AT_5 = 5
# Same cap as the legacy chronological Memory list window.
_CHRONOLOGICAL_TOP = 50


class _ScopeRow:
    """Attribute view so production scope checks can run on fixture dicts."""

    __slots__ = ("scope", "game_session_id", "character_id")

    def __init__(self, entry: dict):
        self.scope = entry.get("scope")
        self.game_session_id = entry.get("game_session_id")
        self.character_id = entry.get("character_id")


def _embedding_query_text(
    *,
    player_action: str,
    blueprint_brief: dict | None,
    campaign_state: dict | None,
) -> str:
    """Action plus Blueprint Brief and Campaign State names. Not kind or scope."""
    parts: list[str] = []
    action = (player_action or "").strip()
    if action:
        parts.append(action)
    parts.extend(_blueprint_entity_names(blueprint_brief))
    parts.extend(_state_name_texts(campaign_state))
    return "\n".join(parts)


def rank_memory_brief_by_embedding(
    memories: list[dict] | None,
    *,
    player_action: str = "",
    blueprint_brief: dict | None = None,
    campaign_state: dict | None = None,
    limit: int = DEFAULT_MEMORY_BRIEF_LIMIT,
    embed_texts=None,
) -> list[dict]:
    """Rank Memory Entries by embedding similarity of body text.

    The query is the player action plus Blueprint Brief and Campaign State
    names. Kind and scope are not embedded. A newer created_at wins only
    when similarity ties, then id, matching Memory Brief selection. Pass
    embed_texts to avoid the live local embedding helper. Vectors are not
    stored.
    """
    if embed_texts is None:
        from services.rag.embeddings import embed_texts as embed_texts

    entries = [entry for entry in (memories or []) if isinstance(entry, dict)]
    size = DEFAULT_MEMORY_BRIEF_LIMIT if limit is None else limit
    if not entries or size < 1:
        return []
    bodies = [str(entry.get("content") or "") for entry in entries]
    query = _embedding_query_text(
        player_action=player_action,
        blueprint_brief=blueprint_brief,
        campaign_state=campaign_state,
    )
    vectors = np.asarray(embed_texts([query, *bodies]), dtype=np.float32)
    scores = vectors[1:] @ vectors[0]
    ranked = [
        (float(scores[index]), _created_at_sort_key(entry), str(entry.get("id") or ""), entry)
        for index, entry in enumerate(entries)
    ]
    ranked.sort(key=lambda item: item[2])
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [entry for _score, _when, _memory_id, entry in ranked[:size]]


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


def _scope_candidates(gold: dict, probe: dict) -> list[dict]:
    audience = probe.get("audience") or "gm"
    return [
        entry
        for entry in list(gold.get("entries") or [])
        if _allowed(
            entry,
            audience=audience,
            game_session_id=probe.get("game_session_id", gold.get("game_session_id")),
            character_id=probe.get("character_id"),
        )
    ]


def _case_from_selection(probe: dict, selected: list[dict], limit: int) -> dict:
    audience = probe.get("audience") or "gm"
    selected_ids = [str(entry.get("id") or "") for entry in selected]
    expected_ids = [str(entry_id) for entry_id in probe.get("expected_ids") or []]
    forbidden = {str(entry_id) for entry_id in probe.get("forbidden_ids") or []}
    return {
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


def _ranker_report(cases: list[dict]) -> dict:
    return {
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


def _fixture_embed_texts(gold: dict):
    """Map fixture body text and probe actions to fixture vectors.

    The live embedding helper is not called. Missing coordinates raise.
    """
    by_text: dict[str, list[float]] = {}
    for entry in gold.get("entries") or []:
        content = str(entry.get("content") or "")
        vector = entry.get("vector")
        if vector is None:
            raise KeyError(f"gold entry {entry.get('id')!r} has no vector")
        by_text[content] = vector
    for probe in gold.get("probes") or []:
        query = _embedding_query_text(
            player_action=str(probe.get("player_action") or ""),
            blueprint_brief=probe.get("blueprint_brief"),
            campaign_state=probe.get("campaign_state"),
        )
        vector = probe.get("query_vector")
        if vector is None:
            raise KeyError(f"gold probe {probe.get('id')!r} has no query_vector")
        by_text[query] = vector

    def embed_texts(texts, batch_size=32):
        del batch_size
        rows = []
        for text in texts:
            try:
                rows.append(by_text[text])
            except KeyError as exc:
                raise KeyError(f"no gold vector for {text!r}") from exc
        return np.asarray(rows, dtype=np.float32)

    return embed_texts


def _chronological_top(entries: list[dict], n: int = _CHRONOLOGICAL_TOP) -> list[dict]:
    """Newest created_at first, then id, capped like the legacy list window."""
    ordered = sorted(
        entries,
        key=lambda entry: (_created_at_sort_key(entry), str(entry.get("id") or "")),
        reverse=True,
    )
    return ordered[:n]


def _gold_only(entries: list[dict], probe: dict) -> list[dict]:
    expected = {str(entry_id) for entry_id in probe.get("expected_ids") or []}
    return [entry for entry in entries if str(entry.get("id") or "") in expected]


def compare_memory_brief_gold_rankers(*, path: Path | None = None) -> dict:
    """Compare production lexical selection with the eval embedding ranker.

    The authorization pool is the uncapped scope-filtered candidate list.
    Ablations rank a chronological top-50 slice and the probe's expected
    ids only. Fixture vectors stand in for the local embedding helper.
    """
    gold = load_memory_brief_gold_set(path)
    embed_texts = _fixture_embed_texts(gold)
    limit = DEFAULT_MEMORY_BRIEF_LIMIT
    pool_names = ("uncapped", "top_50", "gold_only")
    cases = {name: {"lexical": [], "embedding": []} for name in pool_names}
    elapsed = {name: {"lexical": 0.0, "embedding": 0.0} for name in pool_names}
    for probe in gold.get("probes") or []:
        scoped = _scope_candidates(gold, probe)
        pools = {
            "uncapped": scoped,
            "top_50": _chronological_top(scoped),
            "gold_only": _gold_only(scoped, probe),
        }
        signals = {
            "player_action": probe.get("player_action") or "",
            "blueprint_brief": probe.get("blueprint_brief"),
            "campaign_state": probe.get("campaign_state"),
            "limit": limit,
        }
        for name, candidates in pools.items():
            started = time.perf_counter()
            lexical_selected = select_memory_brief(candidates, **signals)
            elapsed[name]["lexical"] += time.perf_counter() - started
            started = time.perf_counter()
            embedding_selected = rank_memory_brief_by_embedding(
                candidates, embed_texts=embed_texts, **signals
            )
            elapsed[name]["embedding"] += time.perf_counter() - started
            cases[name]["lexical"].append(_case_from_selection(probe, lexical_selected, limit))
            cases[name]["embedding"].append(
                _case_from_selection(probe, embedding_selected, limit)
            )
    return {
        "authorization_pool": "uncapped",
        "brief_limit": limit,
        "pools": {
            name: {
                "lexical": {
                    **_ranker_report(cases[name]["lexical"]),
                    "latency_seconds": elapsed[name]["lexical"],
                },
                "embedding": {
                    **_ranker_report(cases[name]["embedding"]),
                    "latency_seconds": elapsed[name]["embedding"],
                },
            }
            for name in pool_names
        },
    }
