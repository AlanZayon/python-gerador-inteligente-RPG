"""Indexing seam: a newly built BookIndex keeps Chunk Provenance."""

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


def _install_index_fakes(monkeypatch, tmp_path):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    monkeypatch.setattr(
        "services.rag.chunking.count_tokens",
        lambda text: max(1, len(text.split())),
    )
    monkeypatch.setattr(
        "services.rag.faiss_store.embed_texts",
        lambda texts, batch_size=32: np.ones((len(texts), 4), dtype=np.float32),
    )
    monkeypatch.setattr("services.rag.indexer.upsert_book_index", lambda **kwargs: None)


def _assert_new_index_provenance(book_id):
    _index, chunks, meta = load_index(book_id)
    assert meta["chunk_schema_version"] == 1
    blob = "\n".join(chunk["text"] for chunk in chunks)
    assert "alpha" in blob
    assert "beta" in blob
    assert "Página" not in blob
    assert any(chunk["page_start"] == 1 and chunk["page_end"] == 2 for chunk in chunks)
    for chunk in chunks:
        assert 1 <= chunk["page_start"] <= chunk["page_end"] <= 2


def test_index_book_does_not_invent_pages_without_marker_evidence(tmp_path, monkeypatch):
    _install_index_fakes(monkeypatch, tmp_path)
    pdf_path = tmp_path / "rules.pdf"
    _write_rules_pdf(pdf_path)

    index_book(
        str(pdf_path),
        "plain-book",
        cleaned_text=("delta rule about potions " * 20),
    )

    _index, chunks, meta = load_index("plain-book")
    assert meta["chunk_schema_version"] == 1
    assert chunks
    for chunk in chunks:
        assert chunk["page_start"] is None
        assert chunk["page_end"] is None
        assert "delta" in chunk["text"]


def test_index_book_persists_chunk_provenance_and_schema_version(tmp_path, monkeypatch):
    _install_index_fakes(monkeypatch, tmp_path)
    pdf_path = tmp_path / "rules.pdf"
    _write_rules_pdf(pdf_path)

    index_book(str(pdf_path), "prov-book", source_filename="rules.pdf")

    _assert_new_index_provenance("prov-book")


def test_ensure_indexed_persists_chunk_provenance_on_new_index(tmp_path, monkeypatch):
    _install_index_fakes(monkeypatch, tmp_path)
    monkeypatch.setattr("services.rag.indexer.find_existing_book", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "services.rag.indexer.fingerprint_pdf",
        lambda path: {
            "sha256": "abc123",
            "book_id": "ensured-book",
            "pages": [],
            "page_count": 2,
        },
    )
    pdf_path = tmp_path / "rules.pdf"
    _write_rules_pdf(pdf_path)

    result = ensure_indexed(str(pdf_path), source_filename="rules.pdf")

    assert result["index_reused"] is False
    _assert_new_index_provenance(result["book_id"])
