"""Typed retrieval: scores, Chunk Provenance, and Retrieval Weak."""

import logging
from unittest.mock import patch

import numpy as np
import pytest

from services.rag.faiss_store import save_index
from services.rag.typed_retrieval import retrieve_typed


@pytest.fixture
def indexed_book(tmp_path, monkeypatch):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    monkeypatch.delenv("RAG_SCORE_FLOOR", raising=False)

    def _save(book_id, chunks, vectors):
        save_index(book_id, chunks, vectors, meta={"source_pdf": "test.pdf"})
        return book_id

    return _save


@patch("services.rag.typed_retrieval.embed_texts")
def test_scored_hit_exposes_score_and_provenance_and_is_not_weak(mock_embed, indexed_book):
    indexed_book(
        "rules",
        [
            {
                "id": 0,
                "text": "A longsword deals 1d8 slashing damage.",
                "token_count": 8,
                "page_start": 12,
                "page_end": 13,
            },
            {
                "id": 1,
                "text": "Torches cost one silver piece.",
                "token_count": 6,
                "page_start": 40,
                "page_end": 40,
            },
        ],
        np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[1.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "longsword damage", top_k=1)

    hit = outcome["results"][0]
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None
    assert hit["chunk_id"] == 0
    assert hit["score"] == pytest.approx(1.0)
    assert hit["page_start"] == 12
    assert hit["page_end"] == 13
    assert hit["text"] == "A longsword deals 1d8 slashing damage."
    assert outcome["decision"] == {
        "top_k": 1,
        "score_floor": None,
        "floor_configured": False,
        "floor_calibrated": False,
    }


def test_missing_book_index_is_retrieval_weak_no_index(indexed_book):
    outcome = retrieve_typed("missing-book", "SECRET_SHEET_HP_12", top_k=4)

    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "no_index"
    assert outcome["results"] == []
    assert outcome["decision"]["top_k"] == 4
    assert outcome["decision"]["floor_configured"] is False
    assert outcome["decision"]["floor_calibrated"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_empty_index_is_retrieval_weak_empty(mock_embed, indexed_book):
    indexed_book("empty", [], np.zeros((0, 3), dtype=np.float32))
    mock_embed.return_value = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("empty", "rules for climbing", top_k=3)

    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "empty"
    assert outcome["results"] == []


@patch("services.rag.typed_retrieval.embed_texts")
def test_stub_only_scores_are_retrieval_weak(mock_embed, indexed_book):
    indexed_book(
        "stubs",
        [
            {
                "id": 0,
                "text": "Opening chapter.",
                "token_count": 2,
                "page_start": 1,
                "page_end": 1,
            },
            {
                "id": 1,
                "text": "Second opening chunk.",
                "token_count": 3,
                "page_start": 1,
                "page_end": 2,
            },
        ],
        np.zeros((2, 3), dtype=np.float32),
    )
    mock_embed.return_value = np.zeros((1, 3), dtype=np.float32)

    outcome = retrieve_typed("stubs", "opening", top_k=2)

    by_id = {hit["chunk_id"]: hit for hit in outcome["results"]}
    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "stub_scores"
    assert by_id[0]["score"] == 0.0
    assert by_id[0]["page_start"] == 1
    assert by_id[0]["page_end"] == 1
    assert by_id[1]["score"] == 0.0
    assert by_id[1]["page_end"] == 2


@patch("services.rag.typed_retrieval.embed_texts")
def test_configured_floor_marks_lower_scores_retrieval_weak(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.75")
    indexed_book(
        "rules",
        [
            {
                "id": 0,
                "text": "Climbing a wet wall is a hard check.",
                "token_count": 8,
                "page_start": 3,
                "page_end": 3,
            }
        ],
        np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.5, 0.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "climb", top_k=1)

    assert outcome["results"][0]["score"] == pytest.approx(0.5)
    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "below_floor"
    assert outcome["decision"]["score_floor"] == pytest.approx(0.75)
    assert outcome["decision"]["floor_configured"] is True
    assert outcome["decision"]["floor_calibrated"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_telemetry_records_scores_and_weakness_without_text_or_secrets(
    mock_embed, indexed_book, caplog
):
    indexed_book(
        "rules",
        [
            {
                "id": 0,
                "text": "PRIVATE_BOOK_SENTENCE about longswords.",
                "token_count": 6,
                "page_start": 12,
                "page_end": 13,
            }
        ],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[1.0, 0.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        outcome = retrieve_typed(
            "rules",
            "SECRET_SHEET_HP_12",
            top_k=1,
            category="mechanics",
        )

    assert outcome["query_category"] == "mechanics"
    assert outcome["retrieval_weak"] is False
    assert "retrieval.typed" in caplog.text
    assert "weak=False" in caplog.text
    assert "reason=None" in caplog.text
    assert "category=mechanics" in caplog.text
    assert "chunk_ids=[0]" in caplog.text
    assert "page_ranges=[(12, 13)]" in caplog.text
    assert "scores=[1.0]" in caplog.text
    assert "floor_calibrated=False" in caplog.text
    assert "SECRET_SHEET_HP_12" not in caplog.text
    assert "PRIVATE_BOOK_SENTENCE" not in caplog.text


def test_missing_index_telemetry_records_no_index_without_the_query(indexed_book, caplog):
    with caplog.at_level(logging.INFO):
        outcome = retrieve_typed("missing-book", "SECRET_SHEET_HP_12", top_k=2)

    assert outcome["reason"] == "no_index"
    assert "reason=no_index" in caplog.text
    assert "weak=True" in caplog.text
    assert "score_count=0" in caplog.text
    assert "SECRET_SHEET_HP_12" not in caplog.text


@patch("services.rag.typed_retrieval.embed_texts")
def test_real_score_without_a_floor_is_not_retrieval_weak(mock_embed, indexed_book):
    indexed_book(
        "rules",
        [{"id": 0, "text": "A modest neighbor.", "token_count": 3, "page_start": 2, "page_end": 2}],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.4, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "anything", top_k=1)

    assert outcome["results"][0]["score"] == pytest.approx(0.4)
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None
    assert outcome["decision"]["score_floor"] is None
    assert outcome["decision"]["floor_configured"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_score_equal_to_configured_floor_is_not_retrieval_weak(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.5")
    indexed_book(
        "rules",
        [{"id": 0, "text": "On the floor.", "token_count": 3, "page_start": 8, "page_end": 8}],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.5, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "floor", top_k=1)

    assert outcome["results"][0]["score"] == pytest.approx(0.5)
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None


@patch("services.rag.typed_retrieval.embed_texts")
def test_stub_scores_win_over_a_configured_floor(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.2")
    indexed_book(
        "stubs",
        [{"id": 0, "text": "Opening chapter.", "token_count": 2, "page_start": 1, "page_end": 1}],
        np.zeros((1, 3), dtype=np.float32),
    )
    mock_embed.return_value = np.zeros((1, 3), dtype=np.float32)

    outcome = retrieve_typed("stubs", "opening", top_k=1)

    assert outcome["results"][0]["score"] == 0.0
    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "stub_scores"


@patch("services.rag.typed_retrieval.embed_texts")
def test_empty_index_stays_empty_when_a_floor_is_configured(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.2")
    indexed_book("empty", [], np.zeros((0, 3), dtype=np.float32))
    mock_embed.return_value = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("empty", "rules", top_k=3)

    assert outcome["retrieval_weak"] is True
    assert outcome["reason"] == "empty"
    assert outcome["decision"]["floor_configured"] is True


@patch("services.rag.typed_retrieval.embed_texts")
def test_mixed_stub_and_real_score_is_not_stub_weak(mock_embed, indexed_book):
    indexed_book(
        "rules",
        [
            {"id": 0, "text": "Real rule text.", "token_count": 3, "page_start": 4, "page_end": 5},
            {"id": 1, "text": "Opening stub.", "token_count": 2, "page_start": 1, "page_end": 1},
        ],
        np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "rule", top_k=2)

    scores = sorted(hit["score"] for hit in outcome["results"])
    assert scores == pytest.approx([0.0, 1.0])
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None


@patch("services.rag.typed_retrieval.embed_texts")
def test_one_score_at_or_above_floor_is_not_retrieval_weak(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.5")
    indexed_book(
        "rules",
        [
            {"id": 0, "text": "Close match.", "token_count": 2, "page_start": 9, "page_end": 9},
            {"id": 1, "text": "Distant match.", "token_count": 2, "page_start": 10, "page_end": 11},
        ],
        np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.9, 0.2, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "mixed", top_k=2)

    by_id = {hit["chunk_id"]: hit["score"] for hit in outcome["results"]}
    assert by_id[0] == pytest.approx(0.9)
    assert by_id[1] == pytest.approx(0.2)
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None


@patch("services.rag.typed_retrieval.embed_texts")
def test_legacy_chunk_without_pages_has_unknown_provenance(mock_embed, indexed_book):
    indexed_book(
        "legacy",
        [{"id": 0, "text": "Legacy chunk with no page fields.", "token_count": 6}],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[1.0, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("legacy", "legacy", top_k=1)

    hit = outcome["results"][0]
    assert hit["page_start"] is None
    assert hit["page_end"] is None
    assert outcome["retrieval_weak"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_invalid_floor_is_ignored(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "not-a-number")
    indexed_book(
        "rules",
        [{"id": 0, "text": "Still a real hit.", "token_count": 4, "page_start": 1, "page_end": 1}],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.4, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "hit", top_k=1)

    assert outcome["results"][0]["score"] == pytest.approx(0.4)
    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None
    assert outcome["decision"]["score_floor"] is None
    assert outcome["decision"]["floor_configured"] is False
    assert outcome["decision"]["floor_calibrated"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_non_finite_floor_is_ignored(mock_embed, indexed_book, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "inf")
    indexed_book(
        "rules",
        [{"id": 0, "text": "Still a real hit.", "token_count": 4, "page_start": 1, "page_end": 1}],
        np.array([[1.0, 0.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.4, 0.0]], dtype=np.float32)

    outcome = retrieve_typed("rules", "hit", top_k=1)

    assert outcome["retrieval_weak"] is False
    assert outcome["reason"] is None
    assert outcome["decision"]["floor_configured"] is False


@patch("services.rag.typed_retrieval.embed_texts")
def test_category_is_recorded_without_replacing_the_query(mock_embed, indexed_book):
    indexed_book(
        "rules",
        [{"id": 0, "text": "The sunken city sleeps.", "token_count": 5, "page_start": 20, "page_end": 20}],
        np.array([[0.0, 1.0]], dtype=np.float32),
    )
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    outcome = retrieve_typed(
        "rules",
        "where is the sunken city",
        top_k=1,
        category="lore",
    )

    assert mock_embed.call_args.args[0] == ["where is the sunken city"]
    assert outcome["query_category"] == "lore"
    assert outcome["results"][0]["text"] == "The sunken city sleeps."
    assert outcome["retrieval_weak"] is False
