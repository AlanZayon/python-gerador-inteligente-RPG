"""Typed BookIndex retrieval: scores, Chunk Provenance, and Retrieval Weak."""

from __future__ import annotations

import contextvars
import logging
import math
import os

from services.rag.config import RAG_TOP_K
from services.rag.embeddings import embed_texts
from services.rag.faiss_store import index_exists, search

logger = logging.getLogger(__name__)

# Set for the duration of one play turn so retrieval.typed joins that request_id.
# Outside a turn the value stays None. Chunk text and the query are never stored here.
_turn_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "retrieval_turn_request_id", default=None
)


def bind_retrieval_request_id(request_id: str):
    """Attach later retrieval telemetry to this turn. Reset with the returned token."""
    return _turn_request_id.set(request_id)


def reset_retrieval_request_id(token) -> None:
    _turn_request_id.reset(token)


def _telemetry_score(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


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


def emit_retrieval_telemetry(outcome: dict, *, request_id: str | None = None) -> None:
    """Log calibration signals. Chunk text, queries, and sheet secrets stay out.

    `request_id` joins the line to a play turn. When omitted, the id bound for
    the current turn is used, or None outside a turn.
    """
    if request_id is None:
        request_id = _turn_request_id.get()
    scores = [_telemetry_score(hit.get("score")) for hit in outcome["results"]]
    numeric = [score for score in scores if score is not None]
    decision = outcome["decision"]
    logger.info(
        "retrieval.typed request_id=%s book_id=%s weak=%s reason=%s category=%s top_k=%s "
        "floor_configured=%s floor_calibrated=%s score_count=%s score_min=%s "
        "score_max=%s scores=%s chunk_ids=%s page_ranges=%s",
        request_id,
        outcome.get("book_id"),
        outcome["retrieval_weak"],
        outcome.get("reason"),
        outcome.get("query_category"),
        decision["top_k"],
        decision["floor_configured"],
        decision["floor_calibrated"],
        len(scores),
        min(numeric) if numeric else None,
        max(numeric) if numeric else None,
        scores,
        [hit.get("chunk_id") for hit in outcome["results"]],
        [(hit.get("page_start"), hit.get("page_end")) for hit in outcome["results"]],
    )


def emit_correlated_retrieval(request_id: str, book_id: str | None, record: dict) -> None:
    """Log one safe retrieval record on the turn's request_id.

    Chunk text and the query stay out. Floor flags stay on the typed retrieval
    line, which already carries the turn request_id; this line does not invent them.
    """
    scores = [_telemetry_score(score) for score in record["scores"]]
    page_ranges = [
        ((pages or {}).get("page_start"), (pages or {}).get("page_end"))
        for pages in record["page_ranges"]
    ]
    logger.info(
        "retrieval.typed request_id=%s book_id=%s weak=%s reason=%s "
        "scores=%s chunk_ids=%s page_ranges=%s",
        request_id,
        book_id,
        record["retrieval_weak"],
        record.get("reason"),
        scores,
        record["chunk_ids"],
        page_ranges,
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
