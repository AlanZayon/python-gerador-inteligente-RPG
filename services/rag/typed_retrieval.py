"""Typed BookIndex retrieval: scores, Chunk Provenance, and Retrieval Weak."""

from __future__ import annotations

import logging
import math
import os

from services.rag.config import RAG_TOP_K
from services.rag.embeddings import embed_texts
from services.rag.faiss_store import index_exists, search

logger = logging.getLogger(__name__)


def configured_score_floor() -> float | None:
    """Optional uncalibrated floor from RAG_SCORE_FLOOR. Unset means no cutoff.

    A configured value is a hook for later measurement (ADR 0012). It is not
    a calibrated similarity truth, and floor_calibrated stays false.
    """
    raw = os.getenv("RAG_SCORE_FLOOR", "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def _decision(top_k: int, score_floor: float | None) -> dict:
    return {
        "top_k": top_k,
        "score_floor": score_floor,
        "floor_configured": score_floor is not None,
        "floor_calibrated": False,
    }


def emit_retrieval_telemetry(outcome: dict) -> None:
    """Log calibration signals. Chunk text, queries, and sheet secrets stay out."""
    scores = [float(hit["score"]) for hit in outcome["results"]]
    decision = outcome["decision"]
    logger.info(
        "retrieval.typed book_id=%s weak=%s reason=%s category=%s top_k=%s "
        "floor_configured=%s floor_calibrated=%s score_count=%s score_min=%s "
        "score_max=%s scores=%s chunk_ids=%s page_ranges=%s",
        outcome.get("book_id"),
        outcome["retrieval_weak"],
        outcome.get("reason"),
        outcome.get("query_category"),
        decision["top_k"],
        decision["floor_configured"],
        decision["floor_calibrated"],
        len(scores),
        min(scores) if scores else None,
        max(scores) if scores else None,
        scores,
        [hit.get("chunk_id") for hit in outcome["results"]],
        [(hit.get("page_start"), hit.get("page_end")) for hit in outcome["results"]],
    )


def _finish(outcome: dict) -> dict:
    emit_retrieval_telemetry(outcome)
    return outcome


def retrieve_typed(
    book_id: str,
    query: str,
    top_k: int | None = None,
    *,
    category: str | None = None,
) -> dict:
    """Search one BookIndex and return scores, provenance, and Retrieval Weak.

    page_start/page_end are copied from the chunk when known and stay None
    when the index has no pages. Weak reasons, in order: no_index, empty,
    stub_scores (every hit is 0.0), then below_floor only when RAG_SCORE_FLOOR
    is a finite number and every score is strictly under it. A real score with
    no configured floor is not weak. The floor is not a calibrated cutoff.
    """
    k = RAG_TOP_K if top_k is None else top_k
    score_floor = configured_score_floor()
    if not index_exists(book_id):
        return _finish(
            {
                "book_id": book_id,
                "query_category": category,
                "results": [],
                "retrieval_weak": True,
                "reason": "no_index",
                "decision": _decision(k, score_floor),
            }
        )
    query_vec = embed_texts([query])[0]
    hits = search(book_id, query_vec, k)
    results = [
        {
            "chunk_id": hit["chunk_id"],
            "text": hit["text"],
            "score": hit["score"],
            "token_count": hit.get("token_count"),
            "page_start": hit.get("page_start"),
            "page_end": hit.get("page_end"),
        }
        for hit in hits
    ]
    if not results:
        weak, reason = True, "empty"
    elif all(float(hit["score"]) == 0.0 for hit in results):
        weak, reason = True, "stub_scores"
    elif score_floor is not None and all(float(hit["score"]) < score_floor for hit in results):
        weak, reason = True, "below_floor"
    else:
        weak, reason = False, None
    return _finish(
        {
            "book_id": book_id,
            "query_category": category,
            "results": results,
            "retrieval_weak": weak,
            "reason": reason,
            "decision": _decision(k, score_floor),
        }
    )
