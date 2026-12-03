"""Retrieval Gold Set metrics against a synthetic BookIndex.

Seam (approved): labeled fixture queries and Precision@k, empty/no-evidence,
and false-positive checks in pytest. No live gateway or embedding model.
"""

from __future__ import annotations

import os

import pytest

from services.rag.retrieval_gold import evaluate_retrieval_gold_set


@pytest.fixture
def gold_index_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    monkeypatch.delenv("RAG_SCORE_FLOOR", raising=False)
    return tmp_path


def test_mechanics_gold_query_precision_at_1_is_one(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    climb = next(case for case in report["cases"] if case["id"] == "climb-dc")
    assert climb["kind"] == "mechanics"
    assert climb["retrieved_chunk_ids"][0] == "climb-athletics"
    assert climb["precision_at_k"] == 1.0
    assert report["precision_at_k"] == 1.0


def test_lore_gold_query_precision_at_1_is_one(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    lore = next(case for case in report["cases"] if case["id"] == "vireth-fate")
    assert lore["kind"] == "lore"
    assert lore["retrieved_chunk_ids"][0] == "vireth-drowned"
    assert lore["precision_at_k"] == 1.0


def test_entity_gold_query_precision_at_1_is_one(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    entity = next(case for case in report["cases"] if case["id"] == "who-is-marrow")
    assert entity["kind"] == "entity"
    assert entity["retrieved_chunk_ids"][0] == "captain-marrow"
    assert entity["precision_at_k"] == 1.0


def test_mechanics_gold_query_precision_at_2_counts_only_labeled_hits(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=2)

    climb = next(case for case in report["cases"] if case["id"] == "climb-dc")
    assert climb["retrieved_chunk_ids"] == ["climb-athletics", "bakery-dawn"]
    assert climb["precision_at_k"] == 0.5
    assert report["precision_at_k"] == 0.5


def test_missing_answer_on_an_empty_book_index_is_empty(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    missing = next(case for case in report["cases"] if case["id"] == "dragon-form")
    assert missing["kind"] == "missing"
    assert missing["retrieved_chunk_ids"] == []
    assert missing["empty"] is True
    assert missing["no_evidence"] is True


def test_unaligned_missing_answer_on_the_book_index_is_no_evidence(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    missing = next(case for case in report["cases"] if case["id"] == "oracle-name")
    assert missing["kind"] == "missing"
    assert missing["empty"] is False
    assert missing["no_evidence"] is True
    assert missing["retrieval_weak"] is True


def test_labeled_off_topic_hit_is_a_false_positive(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    spell = next(case for case in report["cases"] if case["id"] == "wizard-spell-slots")
    assert spell["kind"] == "missing"
    assert spell["retrieved_chunk_ids"][0] == "bakery-dawn"
    assert spell["false_positive"] is True
    assert spell["no_evidence"] is False
    assert spell["retrieval_weak"] is False


def test_mechanics_false_positive_follows_the_off_topic_label(gold_index_dir):
    at_one = evaluate_retrieval_gold_set(k=1)
    climb = next(case for case in at_one["cases"] if case["id"] == "climb-dc")
    assert climb["false_positive"] is False

    at_two = evaluate_retrieval_gold_set(k=2)
    climb = next(case for case in at_two["cases"] if case["id"] == "climb-dc")
    assert climb["retrieved_chunk_ids"][1] == "bakery-dawn"
    assert climb["false_positive"] is True


def test_gold_set_reports_precision_empty_and_false_positive_rates(gold_index_dir):
    report = evaluate_retrieval_gold_set(k=1)

    kinds = {case["kind"] for case in report["cases"]}
    assert {"mechanics", "lore", "entity", "missing"} <= kinds
    assert report["precision_at_k"] == 1.0
    assert report["empty_rate"] == pytest.approx(1 / 6)
    assert report["no_evidence_rate"] == pytest.approx(2 / 6)
    assert report["false_positive_rate"] == 0.5


def test_gold_metrics_ignore_the_uncalibrated_score_floor(gold_index_dir, monkeypatch):
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.99")
    report = evaluate_retrieval_gold_set(k=1)

    spell = next(case for case in report["cases"] if case["id"] == "wizard-spell-slots")
    assert spell["false_positive"] is True
    assert spell["no_evidence"] is False
    assert report["no_evidence_rate"] == pytest.approx(2 / 6)
    assert report["precision_at_k"] == 1.0
    assert os.environ["RAG_SCORE_FLOOR"] == "0.99"


def test_gold_set_does_not_call_a_live_embedder_or_gateway(gold_index_dir, monkeypatch):
    def explode(*_args, **_kwargs):
        raise AssertionError("live embedding model or gateway called")

    monkeypatch.setattr("services.rag.typed_retrieval.embed_texts", explode)
    monkeypatch.setattr("services.rag.embeddings.embed_texts", explode)
    monkeypatch.setattr("services.rag.embeddings._load_model", explode)
    monkeypatch.setattr("services.llm_client.complete", explode)
    monkeypatch.setattr("services.llm_client.chat_completion", explode)

    report = evaluate_retrieval_gold_set(k=1)
    assert report["precision_at_k"] == 1.0
