"""Retrieval Gold Set metrics on a synthetic BookIndex.

Labeled queries (mechanics, lore, entity, missing-answer) run through typed
retrieval. Chunk and query vectors are fixture coordinates for inner-product
search, so CI does not load an embedding model or a live gateway.

Precision@k is the fraction of the top k hits labeled relevant, denominator
k, averaged over queries that name at least one relevant chunk. empty_rate
is the fraction of queries with no hits. no_evidence_rate is the fraction
that are empty or Retrieval Weak. false_positive_rate is, among queries that
label off-topic chunk ids, the fraction whose top k includes one of those ids.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

import services.rag.typed_retrieval as typed_retrieval
from services.rag.faiss_store import save_index
from services.rag.typed_retrieval import retrieve_typed

_FIXTURE = Path(__file__).with_name("retrieval_gold_set.json")


def load_retrieval_gold_set(path: Path | None = None) -> dict:
    fixture = path or _FIXTURE
    return json.loads(Path(fixture).read_text(encoding="utf-8"))


def _precision_at_k(retrieved_ids: list, relevant_ids: list, k: int) -> float:
    relevant = set(relevant_ids)
    hits = sum(1 for chunk_id in list(retrieved_ids)[:k] if chunk_id in relevant)
    return hits / k


def _materialize(gold: dict) -> None:
    chunks = []
    vectors = []
    for chunk in gold["chunks"]:
        chunks.append(
            {
                "id": chunk["id"],
                "text": chunk["text"],
                "token_count": chunk.get("token_count", len(chunk["text"].split())),
                "page_start": chunk.get("page_start"),
                "page_end": chunk.get("page_end"),
            }
        )
        vectors.append(chunk["vector"])
    save_index(
        gold["book_id"],
        chunks,
        np.array(vectors, dtype=np.float32),
        meta={"source_pdf": "retrieval-gold-fixture"},
    )
    for empty in gold.get("empty_books", []):
        dim = int(empty["embedding_dim"])
        save_index(
            empty["book_id"],
            [],
            np.zeros((0, dim), dtype=np.float32),
            meta={"source_pdf": "retrieval-gold-fixture"},
        )


def evaluate_retrieval_gold_set(*, k: int = 1, path: Path | None = None) -> dict:
    """Score the fixture BookIndex. See the module docstring for each rate."""
    gold = load_retrieval_gold_set(path)
    _materialize(gold)
    by_query = {case["query"]: case["vector"] for case in gold["queries"]}

    def embed_texts(texts, batch_size=32):
        return np.array([by_query[text] for text in texts], dtype=np.float32)

    original = typed_retrieval.embed_texts
    labeled_false_positives = 0
    labeled_off_topic = 0
    cases: list[dict] = []
    # The score floor is an uncalibrated hook (ADR 0012), not part of this fixture.
    previous_floor = os.environ.pop("RAG_SCORE_FLOOR", None)
    try:
        typed_retrieval.embed_texts = embed_texts
        for case in gold["queries"]:
            book_id = case.get("book_id", gold["book_id"])
            outcome = retrieve_typed(book_id, case["query"], top_k=k)
            retrieved = [hit["chunk_id"] for hit in outcome["results"]]
            relevant = case["relevant_chunk_ids"]
            precision = _precision_at_k(retrieved, relevant, k) if relevant else None
            empty = not retrieved
            off_topic = set(case.get("off_topic_chunk_ids") or [])
            false_positive = any(chunk_id in off_topic for chunk_id in retrieved)
            if off_topic:
                labeled_off_topic += 1
                labeled_false_positives += int(false_positive)
            cases.append(
                {
                    "id": case["id"],
                    "kind": case["kind"],
                    "retrieved_chunk_ids": retrieved,
                    "precision_at_k": precision,
                    "empty": empty,
                    "retrieval_weak": bool(outcome["retrieval_weak"]),
                    "no_evidence": empty or bool(outcome["retrieval_weak"]),
                    "false_positive": false_positive,
                }
            )
    finally:
        typed_retrieval.embed_texts = original
        if previous_floor is None:
            os.environ.pop("RAG_SCORE_FLOOR", None)
        else:
            os.environ["RAG_SCORE_FLOOR"] = previous_floor

    scored = [case["precision_at_k"] for case in cases if case["precision_at_k"] is not None]
    query_count = len(cases)
    empty_count = sum(1 for case in cases if case["empty"])
    no_evidence_count = sum(1 for case in cases if case["no_evidence"])
    return {
        "book_id": gold["book_id"],
        "k": k,
        "precision_at_k": (sum(scored) / len(scored)) if scored else None,
        "empty_rate": (empty_count / query_count) if query_count else None,
        "no_evidence_rate": (no_evidence_count / query_count) if query_count else None,
        "false_positive_rate": (
            (labeled_false_positives / labeled_off_topic) if labeled_off_topic else None
        ),
        "cases": cases,
    }
