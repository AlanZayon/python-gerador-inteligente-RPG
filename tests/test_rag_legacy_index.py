"""Indexing/load seam: legacy BookIndexes stay readable with unknown provenance."""

import json
import logging

import faiss
import fitz
import numpy as np

from services.rag.faiss_store import load_index
from services.rag.indexer import ensure_indexed, index_book


def _write_rules_pdf(path):
    doc = fitz.open()
    try:
        for body in ("alpha sword rule " * 30, "beta shield rule " * 30):
            page = doc.new_page()
            page.insert_text((72, 72), body)
        doc.save(path)
    finally:
        doc.close()


def _install_rebuild_fakes(monkeypatch):
    monkeypatch.setattr(
        "services.rag.chunking.count_tokens",
        lambda text: max(1, len(text.split())),
    )
    monkeypatch.setattr(
        "services.rag.faiss_store.embed_texts",
        lambda texts, batch_size=32: np.ones((len(texts), 4), dtype=np.float32),
    )
    monkeypatch.setattr("services.rag.indexer.upsert_book_index", lambda **kwargs: None)


def _write_legacy_index(tmp_path, book_id, chunks, meta=None):
    book_dir = tmp_path / book_id
    book_dir.mkdir(parents=True)
    vectors = np.ones((len(chunks), 4), dtype=np.float32)
    index = faiss.IndexFlatIP(4)
    index.add(vectors)
    faiss.write_index(index, str(book_dir / "index.faiss"))
    (book_dir / "chunks.json").write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if meta is not None:
        (book_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return book_dir


def test_legacy_chunks_without_page_fields_load_as_unknown_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "legacy-book",
        [
            {
                "id": "c0",
                "text": "legacy sword rule on an unpaged chunk",
                "token_count": 8,
                "char_start": 0,
            }
        ],
    )

    _index, chunks, _meta = load_index("legacy-book")

    assert len(chunks) == 1
    assert chunks[0]["text"] == "legacy sword rule on an unpaged chunk"
    assert chunks[0]["page_start"] is None
    assert chunks[0]["page_end"] is None
    raw = json.loads((tmp_path / "legacy-book" / "chunks.json").read_text(encoding="utf-8"))
    assert "page_start" not in raw[0]
    assert "page_end" not in raw[0]


def test_loading_index_without_pages_warns_once(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "legacy-warn",
        [
            {
                "id": "c0",
                "text": "legacy shield rule",
                "token_count": 3,
                "char_start": 0,
            }
        ],
    )

    with caplog.at_level(logging.WARNING, logger="services.rag.faiss_store"):
        load_index("legacy-warn")
        load_index("legacy-warn")

    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].lower()
    assert "legacy-warn" in message
    assert "unknown" in message
    assert "force" in message


def test_index_that_records_pages_does_not_warn(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "paged-book",
        [
            {
                "id": "c0",
                "text": "rule from a known page",
                "token_count": 5,
                "char_start": 0,
                "page_start": 3,
                "page_end": 4,
            },
            {
                "id": "c1",
                "text": "rule with no marker evidence",
                "token_count": 5,
                "char_start": 40,
                "page_start": None,
                "page_end": None,
            },
        ],
        meta={"chunk_schema_version": 1, "chunk_count": 2},
    )

    with caplog.at_level(logging.WARNING, logger="services.rag.faiss_store"):
        _index, chunks, meta = load_index("paged-book")

    assert meta["chunk_schema_version"] == 1
    assert chunks[0]["page_start"] == 3
    assert chunks[0]["page_end"] == 4
    assert chunks[1]["page_start"] is None
    assert chunks[1]["page_end"] is None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_ensure_indexed_reuses_index_when_schema_version_is_behind(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "stale-schema",
        [
            {
                "id": "c0",
                "text": "unpaged legacy rule",
                "token_count": 3,
                "char_start": 0,
            }
        ],
        meta={"chunk_schema_version": 0, "chunk_count": 1},
    )
    monkeypatch.setattr(
        "services.rag.indexer.find_existing_book",
        lambda *args, **kwargs: type("Row", (), {"book_id": "stale-schema", "chunk_count": 1})(),
    )
    monkeypatch.setattr(
        "services.rag.indexer.fingerprint_pdf",
        lambda path: {
            "sha256": "abc123",
            "book_id": "stale-schema",
            "pages": [],
            "page_count": 1,
        },
    )

    with caplog.at_level(logging.WARNING, logger="services.rag.faiss_store"):
        result = ensure_indexed("unused.pdf")

    assert result["index_reused"] is True
    assert result["skipped"] is True
    assert result["book_id"] == "stale-schema"
    stored = json.loads((tmp_path / "stale-schema" / "chunks.json").read_text(encoding="utf-8"))
    assert stored[0]["text"] == "unpaged legacy rule"
    assert "page_start" not in stored[0]
    meta = json.loads((tmp_path / "stale-schema" / "meta.json").read_text(encoding="utf-8"))
    assert meta["chunk_schema_version"] == 0
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "unknown" in warnings[0].lower()
    assert "stale-schema" in warnings[0].lower()


def test_force_reindex_rebuilds_legacy_index_with_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _install_rebuild_fakes(monkeypatch)
    _write_legacy_index(
        tmp_path,
        "legacy-force",
        [
            {
                "id": "c0",
                "text": "unpaged legacy rule",
                "token_count": 3,
                "char_start": 0,
            }
        ],
        meta={"chunk_schema_version": 0, "chunk_count": 1},
    )
    pdf_path = tmp_path / "rules.pdf"
    _write_rules_pdf(pdf_path)
    monkeypatch.setattr(
        "services.rag.indexer.find_existing_book",
        lambda *args, **kwargs: type("Row", (), {"book_id": "legacy-force", "chunk_count": 1})(),
    )
    monkeypatch.setattr(
        "services.rag.indexer.fingerprint_pdf",
        lambda path: {
            "sha256": "abc123",
            "book_id": "legacy-force",
            "pages": [],
            "page_count": 2,
        },
    )

    result = ensure_indexed(str(pdf_path), force=True)

    assert result["index_reused"] is False
    assert result["book_id"] == "legacy-force"
    _index, chunks, meta = load_index("legacy-force")
    assert meta["chunk_schema_version"] == 1
    blob = "\n".join(chunk["text"] for chunk in chunks)
    assert "alpha" in blob
    assert "beta" in blob
    assert "unpaged legacy rule" not in blob
    assert "Página" not in blob
    assert any(chunk["page_start"] == 1 and chunk["page_end"] == 2 for chunk in chunks)
    for chunk in chunks:
        assert 1 <= chunk["page_start"] <= chunk["page_end"] <= 2


def test_ensure_indexed_keeps_older_schema_when_pages_are_already_recorded(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "schema-only",
        [
            {
                "id": "c0",
                "text": "paged rule that must stay",
                "token_count": 5,
                "char_start": 0,
                "page_start": 2,
                "page_end": 2,
            }
        ],
        meta={"chunk_schema_version": 0, "chunk_count": 1},
    )
    monkeypatch.setattr(
        "services.rag.indexer.find_existing_book",
        lambda *args, **kwargs: type("Row", (), {"book_id": "schema-only", "chunk_count": 1})(),
    )
    monkeypatch.setattr(
        "services.rag.indexer.fingerprint_pdf",
        lambda path: {
            "sha256": "def456",
            "book_id": "schema-only",
            "pages": [],
            "page_count": 1,
        },
    )

    with caplog.at_level(logging.WARNING, logger="services.rag.faiss_store"):
        result = ensure_indexed("unused.pdf")

    assert result["index_reused"] is True
    stored = json.loads((tmp_path / "schema-only" / "chunks.json").read_text(encoding="utf-8"))
    assert stored[0]["text"] == "paged rule that must stay"
    assert stored[0]["page_start"] == 2
    assert stored[0]["page_end"] == 2
    meta = json.loads((tmp_path / "schema-only" / "meta.json").read_text(encoding="utf-8"))
    assert meta["chunk_schema_version"] == 0
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_index_book_without_force_keeps_legacy_chunks_and_warns(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    _write_legacy_index(
        tmp_path,
        "cli-legacy",
        [
            {
                "id": "c0",
                "text": "unpaged legacy rule",
                "token_count": 3,
                "char_start": 0,
            }
        ],
    )

    with caplog.at_level(logging.WARNING, logger="services.rag.faiss_store"):
        result = index_book("unused.pdf", "cli-legacy")

    assert result["skipped"] is True
    assert result["index_reused"] is True
    stored = json.loads((tmp_path / "cli-legacy" / "chunks.json").read_text(encoding="utf-8"))
    assert stored[0]["text"] == "unpaged legacy rule"
    assert "page_start" not in stored[0]
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "unknown" in warnings[0].lower()
    assert "cli-legacy" in warnings[0].lower()
