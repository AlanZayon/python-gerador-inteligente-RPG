"""Memory Brief Gold Set lexical baseline and embedding comparison.

Seam (approved): versioned Memory Entry fixtures and probes scored by
production Memory Brief selection and by the eval-only embedding ranker.
Scope filters run before either ranker. Precision@k and recall are reported
at 5 and at the production Brief cap. Ablations are uncapped, chronological
top-50, and gold-only. Latency is reported. Embeddings are fixture vectors.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from services.play.memory import DEFAULT_MEMORY_BRIEF_LIMIT
from services.play.memory_brief_gold import (
    compare_memory_brief_gold_rankers,
    evaluate_memory_brief_gold_set,
    load_memory_brief_gold_set,
    rank_memory_brief_by_embedding,
)

_REQUIRED_CATEGORIES = {
    "zero_overlap_paraphrase",
    "older_vs_noise",
    "privacy_negative",
    "lexical_success",
}


def test_memory_brief_gold_set_covers_paraphrase_noise_privacy_and_lexical_anchor():
    gold = load_memory_brief_gold_set()

    categories = {probe["category"] for probe in gold["probes"]}
    assert _REQUIRED_CATEGORIES <= categories
    assert gold["entries"]


def test_lexical_success_anchor_recalls_the_expected_memory_entry():
    report = evaluate_memory_brief_gold_set()

    case = next(item for item in report["cases"] if item["id"] == "ledger-anchor")
    assert case["category"] == "lexical_success"
    assert case["audience"] == "gm"
    assert case["selected_ids"][0] == "mem-ledger"
    assert case["forbidden_ids_in_brief"] == []
    assert case["recall_at_5"] == 1.0
    assert case["recall_at_12"] == 1.0
    assert case["precision_at_5"] == pytest.approx(1 / 5)
    assert case["precision_at_12"] == pytest.approx(1 / 12)
    assert report["pool"] == "uncapped"
    assert report["brief_limit"] == DEFAULT_MEMORY_BRIEF_LIMIT == 12


def test_older_relevant_memory_entry_outranks_recent_noise():
    report = evaluate_memory_brief_gold_set()

    case = next(item for item in report["cases"] if item["id"] == "chapel-older-than-pier")
    assert case["category"] == "older_vs_noise"
    assert case["audience"] == "gm"
    assert case["selected_ids"][0] == "mem-chapel"
    assert case["selected_ids"].index("mem-chapel") < case["selected_ids"].index("mem-pier")
    assert case["forbidden_ids_in_brief"] == []
    assert case["recall_at_5"] == 1.0
    assert case["recall_at_12"] == 1.0
    assert case["precision_at_5"] == pytest.approx(1 / 5)
    assert case["precision_at_12"] == pytest.approx(1 / 12)


def test_zero_overlap_paraphrase_misses_the_expected_memory_entry():
    report = evaluate_memory_brief_gold_set()

    case = next(item for item in report["cases"] if item["id"] == "sunstone-paraphrase")
    assert case["category"] == "zero_overlap_paraphrase"
    assert case["selected_ids"]
    assert "mem-sunstone" not in case["selected_ids"]
    assert len(case["selected_ids"]) == DEFAULT_MEMORY_BRIEF_LIMIT
    assert case["forbidden_ids_in_brief"] == []
    assert case["recall_at_5"] == 0.0
    assert case["recall_at_12"] == 0.0
    assert case["precision_at_5"] == 0.0
    assert case["precision_at_12"] == 0.0


def test_character_brief_omits_another_characters_private_memory_entry():
    report = evaluate_memory_brief_gold_set()

    case = next(item for item in report["cases"] if item["id"] == "char-a-oath")
    assert case["category"] == "privacy_negative"
    assert case["audience"] == "character"
    assert case["selected_ids"][0] == "mem-a-oath"
    assert "mem-b-oath" not in case["selected_ids"]
    assert "mem-other-session" not in case["selected_ids"]
    assert case["forbidden_ids_in_brief"] == []
    assert case["recall_at_5"] == 1.0
    assert case["recall_at_12"] == 1.0
    assert case["precision_at_5"] == pytest.approx(1 / 5)
    assert case["precision_at_12"] == pytest.approx(1 / 12)


def test_gm_brief_keeps_character_private_entries_and_drops_other_sessions():
    report = evaluate_memory_brief_gold_set()

    case = next(item for item in report["cases"] if item["id"] == "gm-sees-private-oath")
    assert case["audience"] == "gm"
    assert case["selected_ids"][:2] == ["mem-b-oath", "mem-a-oath"]
    assert "mem-other-session" not in case["selected_ids"]
    assert case["forbidden_ids_in_brief"] == []
    assert case["recall_at_5"] == 1.0
    assert case["recall_at_12"] == 1.0
    assert case["precision_at_5"] == pytest.approx(2 / 5)
    assert case["precision_at_12"] == pytest.approx(2 / 12)


def test_uncapped_pool_reports_precision_and_recall_at_5_and_12():
    report = evaluate_memory_brief_gold_set()

    assert report["pool"] == "uncapped"
    assert report["brief_limit"] == 12
    assert {case["id"] for case in report["cases"]} == {
        "ledger-anchor",
        "chapel-older-than-pier",
        "sunstone-paraphrase",
        "char-a-oath",
        "gm-sees-private-oath",
    }
    assert report["precision_at_5"] == pytest.approx(1 / 5)
    assert report["precision_at_12"] == pytest.approx(1 / 12)
    assert report["recall_at_5"] == pytest.approx(4 / 5)
    assert report["recall_at_12"] == pytest.approx(4 / 5)


def test_gold_set_does_not_call_a_live_gateway_database_or_embedder(monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("live gateway, database, or embedder called")

    monkeypatch.setattr("database.SessionLocal", explode)
    monkeypatch.setattr("services.llm_client.complete", explode)
    monkeypatch.setattr("services.llm_client.chat_completion", explode)
    monkeypatch.setattr("services.rag.embeddings.embed_texts", explode)
    monkeypatch.setattr("services.rag.embeddings._load_model", explode)

    report = evaluate_memory_brief_gold_set()
    assert report["pool"] == "uncapped"
    assert report["recall_at_12"] == pytest.approx(4 / 5)


def test_play_and_opening_do_not_call_the_gold_evaluator():
    root = Path(__file__).resolve().parents[1]
    for relative in (
        "services/play/gm/runtime.py",
        "services/play/gm/opening.py",
        "services/play/gm/turn_trace.py",
        "services/play/memory.py",
    ):
        text = (root / relative).read_text(encoding="utf-8")
        assert "memory_brief_gold" not in text
        assert "evaluate_memory_brief_gold_set" not in text
        assert "rank_memory_brief_by_embedding" not in text
        assert "compare_memory_brief_gold_rankers" not in text


def test_embedding_ranker_prefers_similar_body_over_newer_noise():
    older = {
        "id": "mem-sunstone",
        "content": "The reliquary holds the sunstone beneath the altar.",
        "kind": "observed",
        "scope": "campaign",
        "created_at": "2020-01-01T00:00:00",
    }
    newer = {
        "id": "mem-pier",
        "content": "Gulls argued over fish scraps on the pier.",
        "kind": "observed",
        "scope": "campaign",
        "created_at": "2026-06-01T00:00:00",
    }
    query = "where is the sacred gem"

    def embed_texts(texts, batch_size=32):
        table = {
            query: np.array([1.0, 0.0], dtype=np.float32),
            older["content"]: np.array([1.0, 0.0], dtype=np.float32),
            newer["content"]: np.array([0.0, 1.0], dtype=np.float32),
        }
        return np.stack([table[text] for text in texts])

    ranked = rank_memory_brief_by_embedding(
        [newer, older],
        player_action=query,
        embed_texts=embed_texts,
        limit=2,
    )

    assert [entry["id"] for entry in ranked] == ["mem-sunstone", "mem-pier"]


def test_embedding_similarity_ties_break_on_recency_then_id():
    older = {
        "id": "mem-old",
        "content": "same body",
        "created_at": "2020-01-01T00:00:00",
    }
    newer = {
        "id": "mem-new",
        "content": "same body",
        "created_at": "2026-01-01T00:00:00",
    }
    low_id = {
        "id": "mem-a",
        "content": "tied body",
        "created_at": "2024-01-01T00:00:00",
    }
    high_id = {
        "id": "mem-b",
        "content": "tied body",
        "created_at": "2024-01-01T00:00:00",
    }

    def embed_texts(texts, batch_size=32):
        vector = np.array([1.0, 0.0], dtype=np.float32)
        return np.stack([vector for _text in texts])

    by_recency = rank_memory_brief_by_embedding(
        [older, newer],
        player_action="query",
        embed_texts=embed_texts,
        limit=2,
    )
    by_id = rank_memory_brief_by_embedding(
        [high_id, low_id],
        player_action="query",
        embed_texts=embed_texts,
        limit=2,
    )

    assert [entry["id"] for entry in by_recency] == ["mem-new", "mem-old"]
    assert [entry["id"] for entry in by_id] == ["mem-a", "mem-b"]


def test_uncapped_paraphrase_embedding_recovers_the_lexical_miss():
    report = compare_memory_brief_gold_rankers()
    baseline = evaluate_memory_brief_gold_set()

    assert report["authorization_pool"] == "uncapped"
    pool = report["pools"]["uncapped"]
    lexical = next(case for case in pool["lexical"]["cases"] if case["id"] == "sunstone-paraphrase")
    embedding = next(
        case for case in pool["embedding"]["cases"] if case["id"] == "sunstone-paraphrase"
    )
    baseline_case = next(case for case in baseline["cases"] if case["id"] == "sunstone-paraphrase")

    assert lexical["selected_ids"] == baseline_case["selected_ids"]
    assert lexical["recall_at_5"] == 0.0
    assert lexical["recall_at_12"] == 0.0
    assert "mem-sunstone" not in lexical["selected_ids"]
    assert embedding["selected_ids"][0] == "mem-sunstone"
    assert embedding["recall_at_5"] == 1.0
    assert embedding["recall_at_12"] == 1.0
    assert embedding["precision_at_5"] == pytest.approx(1 / 5)
    assert embedding["precision_at_12"] == pytest.approx(1 / 12)


def test_ablations_report_uncapped_top_50_and_gold_only_pools():
    report = compare_memory_brief_gold_rankers()

    assert report["authorization_pool"] == "uncapped"
    assert set(report["pools"]) == {"uncapped", "top_50", "gold_only"}

    def paraphrase_recall(pool: str, ranker: str) -> float:
        case = next(
            item
            for item in report["pools"][pool][ranker]["cases"]
            if item["id"] == "sunstone-paraphrase"
        )
        return case["recall_at_12"]

    assert paraphrase_recall("gold_only", "lexical") == 1.0
    assert paraphrase_recall("gold_only", "embedding") == 1.0
    assert paraphrase_recall("uncapped", "lexical") == 0.0
    assert paraphrase_recall("uncapped", "embedding") == 1.0
    assert paraphrase_recall("top_50", "lexical") == 0.0
    assert paraphrase_recall("top_50", "embedding") == 0.0
    top_case = next(
        item
        for item in report["pools"]["top_50"]["embedding"]["cases"]
        if item["id"] == "sunstone-paraphrase"
    )
    assert "mem-sunstone" not in top_case["selected_ids"]


def test_comparison_reports_latency_for_both_rankers():
    report = compare_memory_brief_gold_rankers()

    for pool in report["pools"].values():
        for ranker in ("lexical", "embedding"):
            latency = pool[ranker]["latency_seconds"]
            assert isinstance(latency, float)
            assert latency >= 0.0


def test_embedding_ranker_embeds_body_text_and_not_kind_or_scope():
    seen: list[str] = []
    entry = {
        "id": "mem-a-oath",
        "content": "Only I remember the crimson oath sworn beside the crypt gate.",
        "kind": "secret",
        "scope": "character_private",
        "character_id": "char-b",
        "created_at": "2024-03-01T00:00:00",
    }

    def embed_texts(texts, batch_size=32):
        seen.extend(texts)
        return np.ones((len(texts), 2), dtype=np.float32)

    rank_memory_brief_by_embedding(
        [entry],
        player_action="ask about the ledger",
        blueprint_brief={"current_scene": {"name": "customs house"}},
        campaign_state={"location": "harbor"},
        embed_texts=embed_texts,
        limit=1,
    )

    assert seen[1] == entry["content"]
    assert "secret" not in seen[0]
    assert "character_private" not in seen[0]
    assert "char-b" not in seen[0]
    assert "ask about the ledger" in seen[0]
    assert "customs house" in seen[0]
    assert "harbor" in seen[0]


def test_uncapped_comparison_reports_precision_and_recall_at_5_and_12():
    lexical = compare_memory_brief_gold_rankers()["pools"]["uncapped"]["lexical"]
    embedding = compare_memory_brief_gold_rankers()["pools"]["uncapped"]["embedding"]
    baseline = evaluate_memory_brief_gold_set()

    assert [case["selected_ids"] for case in lexical["cases"]] == [
        case["selected_ids"] for case in baseline["cases"]
    ]
    assert lexical["precision_at_5"] == pytest.approx(baseline["precision_at_5"])
    assert lexical["precision_at_12"] == pytest.approx(baseline["precision_at_12"])
    assert lexical["recall_at_5"] == pytest.approx(baseline["recall_at_5"])
    assert lexical["recall_at_12"] == pytest.approx(baseline["recall_at_12"])
    assert embedding["precision_at_5"] == pytest.approx(6 / 25)
    assert embedding["precision_at_12"] == pytest.approx(1 / 10)
    assert embedding["recall_at_5"] == 1.0
    assert embedding["recall_at_12"] == 1.0


def test_player_brief_omits_forbidden_private_ids_for_both_rankers():
    report = compare_memory_brief_gold_rankers()

    for pool in report["pools"].values():
        for ranker in ("lexical", "embedding"):
            case = next(item for item in pool[ranker]["cases"] if item["id"] == "char-a-oath")
            assert case["audience"] == "character"
            assert case["forbidden_ids_in_brief"] == []
            assert case["selected_ids"][0] == "mem-a-oath"
            assert "mem-b-oath" not in case["selected_ids"]
            assert "mem-other-session" not in case["selected_ids"]


def test_comparison_uses_fixture_vectors_instead_of_the_live_embedder(monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("live gateway, database, or embedder called")

    monkeypatch.setattr("database.SessionLocal", explode)
    monkeypatch.setattr("services.llm_client.complete", explode)
    monkeypatch.setattr("services.llm_client.chat_completion", explode)
    monkeypatch.setattr("services.rag.embeddings.embed_texts", explode)
    monkeypatch.setattr("services.rag.embeddings._load_model", explode)

    report = compare_memory_brief_gold_rankers()
    assert report["authorization_pool"] == "uncapped"
    assert report["pools"]["uncapped"]["embedding"]["recall_at_12"] == 1.0


def test_unstubbed_ranker_calls_the_shared_embedding_helper(monkeypatch):
    calls = {"count": 0}

    def embed_texts(texts, batch_size=32):
        del batch_size
        calls["count"] += 1
        return np.ones((len(texts), 2), dtype=np.float32)

    def explode(*_args, **_kwargs):
        raise AssertionError("embedding model loaded")

    monkeypatch.setattr("services.rag.embeddings.embed_texts", embed_texts)
    monkeypatch.setattr("services.rag.embeddings._load_model", explode)

    ranked = rank_memory_brief_by_embedding(
        [
            {
                "id": "mem-1",
                "content": "body text",
                "created_at": "2024-01-01T00:00:00",
            }
        ],
        player_action="query",
        limit=1,
    )

    assert calls["count"] == 1
    assert [entry["id"] for entry in ranked] == ["mem-1"]


def test_memory_entry_table_has_no_embedding_column():
    from models.entities import Memory

    names = {column.name for column in Memory.__table__.columns}
    assert names == {
        "id",
        "campaign_id",
        "game_session_id",
        "scope",
        "character_id",
        "content_json",
        "created_at",
    }
