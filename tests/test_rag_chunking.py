"""Tests for RAG text chunking."""

from unittest.mock import patch

from services.rag.chunking import chunk_extracted_text, chunk_text


def _fake_count_tokens(text: str) -> int:
    """Approximate token count without loading embedding model."""
    return max(1, len(text.split()))


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_chunk_text_respects_max_tokens(mock_count):
    # Short paragraphs so chunker can merge/split predictably
    paragraph = "word " * 60
    text = (paragraph.strip() + "\n\n") * 8

    chunks = chunk_text(text, min_tokens=50, max_tokens=100, overlap_tokens=10)

    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk["token_count"] <= 110
        assert chunk["text"].strip()


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_single_page_text_retains_page_range_on_chunks(mock_count):
    raw = "--- Página 7 ---\n" + ("gamma rule text " * 12)
    chunks = chunk_extracted_text(raw, min_tokens=1, max_tokens=200, overlap_tokens=0)

    assert chunks
    assert all(chunk["page_start"] == 7 and chunk["page_end"] == 7 for chunk in chunks)
    assert all("Página" not in chunk["text"] for chunk in chunks)
    assert any("gamma" in chunk["text"] for chunk in chunks)


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_cross_page_chunk_stores_page_interval(mock_count):
    raw = (
        "--- Página 2 ---\n"
        "alpha rule about swords and steel\n"
        "--- Página 5 ---\n"
        "beta rule about shields and walls\n"
    )
    chunks = chunk_extracted_text(raw, min_tokens=1, max_tokens=80, overlap_tokens=0)

    spanning = [chunk for chunk in chunks if "alpha" in chunk["text"] and "beta" in chunk["text"]]
    assert len(spanning) == 1
    assert spanning[0]["page_start"] == 2
    assert spanning[0]["page_end"] == 5


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_split_chunks_keep_only_their_own_pages(mock_count):
    raw = (
        "--- Página 2 ---\n"
        + ("alpha sword rule " * 30)
        + "\n--- Página 5 ---\n"
        + ("beta shield rule " * 30)
    )
    chunks = chunk_extracted_text(raw, min_tokens=1, max_tokens=20, overlap_tokens=0)

    assert len(chunks) >= 2
    saw_alpha = False
    saw_beta = False
    for chunk in chunks:
        has_alpha = "alpha" in chunk["text"]
        has_beta = "beta" in chunk["text"]
        if has_alpha and not has_beta:
            saw_alpha = True
            assert chunk["page_start"] == 2
            assert chunk["page_end"] == 2
        elif has_beta and not has_alpha:
            saw_beta = True
            assert chunk["page_start"] == 5
            assert chunk["page_end"] == 5
        else:
            assert chunk["page_start"] == 2
            assert chunk["page_end"] == 5
    assert saw_alpha and saw_beta


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_cleaning_preserves_page_association_for_indexing(mock_count):
    raw = (
        "--- Página 4 ---\n"
        "Running Header\n"
        "The sword deals extra damage on a hit.\n"
        "--- Página 9 ---\n"
        "Running Header\n"
        "The shield grants cover to allies.\n"
        "--- Página 12 ---\n"
        "Running Header\n"
        "The wand sheds light in darkness.\n"
    )
    chunks = chunk_extracted_text(raw, min_tokens=1, max_tokens=200, overlap_tokens=0)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert "Running Header" not in chunk["text"]
    assert "Página" not in chunk["text"]
    assert "sword" in chunk["text"]
    assert "shield" in chunk["text"]
    assert "wand" in chunk["text"]
    assert chunk["page_start"] == 4
    assert chunk["page_end"] == 12


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_chunks_without_page_evidence_have_unknown_provenance(mock_count):
    raw = "delta rule about potions and herbs without any page marker\n"
    chunks = chunk_extracted_text(raw, min_tokens=1, max_tokens=50, overlap_tokens=0)

    assert chunks
    for chunk in chunks:
        assert chunk["page_start"] is None
        assert chunk["page_end"] is None
        assert "delta" in chunk["text"]


@patch("services.rag.chunking.count_tokens", side_effect=_fake_count_tokens)
def test_chunk_text_overlap_preserves_context(mock_count):
    text = "\n\n".join([f"Section {i}. " + "detail " * 30 for i in range(8)])

    chunks = chunk_text(text, min_tokens=40, max_tokens=80, overlap_tokens=15)

    assert len(chunks) >= 2
    # Later chunks should start with overlap from previous content
    if len(chunks) >= 2:
        words_chunk0 = set(chunks[0]["text"].split()[-10:])
        words_chunk1 = set(chunks[1]["text"].split()[:20:])
        assert words_chunk0 & words_chunk1
