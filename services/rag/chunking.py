"""Split cleaned text into overlapping token-sized chunks."""

from services.rag.config import (
    RAG_CHUNK_MAX_TOKENS,
    RAG_CHUNK_MIN_TOKENS,
    RAG_CHUNK_OVERLAP_TOKENS,
)
from services.rag.embeddings import count_tokens
from services.rag.pdf_text import clean_text_with_pages


def _split_paragraphs(text: str) -> list[str]:
    parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    if parts:
        return parts
    return [text] if text.strip() else []


def _paragraph_spans(text: str) -> list[tuple[int, str]]:
    """Paragraphs with the same text as _split_paragraphs, plus source offsets."""
    paragraphs = _split_paragraphs(text)
    spans: list[tuple[int, str]] = []
    search = 0
    for para in paragraphs:
        idx = text.find(para, search)
        if idx < 0:
            idx = text.find(para)
        if idx < 0:
            raise ValueError("cleaned paragraph is not present in the source text")
        spans.append((idx, para))
        search = idx + len(para)
    return spans


def _attach_pages(
    source: str,
    source_pages: list[int | None],
    units: list[str],
) -> list[tuple[str, list[int | None]]]:
    """Pair each unit with the source pages of its characters, in order."""
    located: list[tuple[str, list[int | None]]] = []
    search = 0
    for unit in units:
        idx = source.find(unit, search)
        if idx < 0:
            idx = source.find(unit)
        if idx < 0:
            raise ValueError("chunk unit is not present in its source paragraph")
        located.append((unit, list(source_pages[idx:idx + len(unit)])))
        search = idx + len(unit)
    return located


def _take_last_tokens_with_pages(
    text: str,
    pages: list[int | None],
    n_tokens: int,
) -> tuple[str, list[int | None]]:
    """Same suffix as the historical overlap helper, with a parallel page map."""
    if n_tokens <= 0 or not text:
        return "", []
    words: list[tuple[str, list[int | None]]] = []
    i = 0
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        j = i
        while j < len(text) and not text[j].isspace():
            j += 1
        words.append((text[i:j], list(pages[i:j])))
        i = j
    if not words:
        return "", []

    chosen: int | None = None
    word_strs = [word for word, _pages in words]
    for start in range(len(word_strs)):
        candidate = " ".join(word_strs[start:])
        if count_tokens(candidate) >= n_tokens:
            chosen = start
            break
    if chosen is None:
        return text, list(pages)

    out: list[str] = []
    out_pages: list[int | None] = []
    for index, (word, word_pages) in enumerate(words[chosen:]):
        if index:
            out.append(" ")
            out_pages.append(None)
        out.append(word)
        out_pages.extend(word_pages)
    return "".join(out), out_pages


def _page_range(pages: list[int | None]) -> tuple[int | None, int | None]:
    known = [page for page in pages if page is not None]
    if not known:
        return None, None
    return min(known), max(known)


def chunk_text(
    text: str,
    min_tokens: int = RAG_CHUNK_MIN_TOKENS,
    max_tokens: int = RAG_CHUNK_MAX_TOKENS,
    overlap_tokens: int = RAG_CHUNK_OVERLAP_TOKENS,
    char_pages: list[int | None] | None = None,
) -> list[dict]:
    """
    Build chunks of min_tokens..max_tokens with overlap between consecutive chunks.

    Each chunk: {id, text, token_count, char_start, page_start, page_end}.
    page_start/page_end are the evidenced source pages in the chunk, or None
    when no page marker covers that text. They are never guessed.
    """
    if char_pages is None:
        char_pages = [None] * len(text)
    elif len(char_pages) != len(text):
        raise ValueError("char_pages length must match text")

    paragraphs = _paragraph_spans(text)
    if not paragraphs:
        return []

    chunks: list[dict] = []
    buffer = ""
    buffer_pages: list[int | None] = []
    char_start = 0

    def flush_buffer(force: bool = False) -> None:
        nonlocal buffer, buffer_pages, char_start
        if not buffer.strip():
            return
        tok = count_tokens(buffer)
        if not force and tok < min_tokens:
            return

        stripped = buffer.strip()
        leading = len(buffer) - len(buffer.lstrip())
        page_start, page_end = _page_range(buffer_pages[leading:leading + len(stripped)])
        chunks.append(
            {
                "id": len(chunks),
                "text": stripped,
                "token_count": tok,
                "char_start": char_start,
                "page_start": page_start,
                "page_end": page_end,
            }
        )
        overlap_prefix, overlap_pages = _take_last_tokens_with_pages(
            buffer, buffer_pages, overlap_tokens
        )
        buffer = overlap_prefix
        buffer_pages = overlap_pages
        if overlap_prefix:
            buffer = overlap_prefix + "\n\n"
            buffer_pages = overlap_pages + [None, None]

    for para_start, para in paragraphs:
        para_pages = list(char_pages[para_start:para_start + len(para)])
        candidate = (buffer + para).strip() if buffer else para
        tok = count_tokens(candidate)

        if tok <= max_tokens:
            if buffer and not buffer.endswith("\n\n"):
                buffer += "\n\n"
                buffer_pages.extend([None, None])
            buffer += para
            buffer_pages.extend(para_pages)
            continue

        # Current buffer full — flush if big enough
        if buffer.strip():
            flush_buffer(force=count_tokens(buffer) >= min_tokens)
            if not buffer:
                char_start = text.find(para, char_start)

        # Paragraph alone may exceed max — split by sentences, then by words
        if count_tokens(para) > max_tokens:
            sentences = [s.strip() for s in para.replace(". ", ".\n").split("\n") if s.strip()]
            unit_strs = sentences if len(sentences) > 1 else para.split()
            units = _attach_pages(para, para_pages, unit_strs)
            for unit, unit_pages in units:
                candidate = (buffer + " " + unit).strip() if buffer else unit
                if count_tokens(candidate) > max_tokens:
                    if buffer.strip():
                        flush_buffer(force=True)
                    words = _attach_pages(unit, unit_pages, unit.split())
                    word_buf = ""
                    word_buf_pages: list[int | None] = []
                    for word, word_pages in words:
                        trial = (word_buf + " " + word).strip() if word_buf else word
                        if count_tokens(trial) > max_tokens and word_buf:
                            buffer = word_buf
                            buffer_pages = word_buf_pages
                            flush_buffer(force=True)
                            word_buf = word
                            word_buf_pages = list(word_pages)
                        elif word_buf:
                            word_buf = word_buf + " " + word
                            word_buf_pages = word_buf_pages + [None] + list(word_pages)
                        else:
                            word_buf = word
                            word_buf_pages = list(word_pages)
                    if word_buf:
                        buffer = word_buf
                        buffer_pages = word_buf_pages
                else:
                    if buffer and not buffer.endswith(" "):
                        buffer += " "
                        buffer_pages.append(None)
                    buffer += unit
                    buffer_pages.extend(unit_pages)
        else:
            buffer = para
            buffer_pages = list(para_pages)

    if buffer.strip():
        flush_buffer(force=True)

    return chunks


def chunk_extracted_text(
    raw: str,
    min_tokens: int = RAG_CHUNK_MIN_TOKENS,
    max_tokens: int = RAG_CHUNK_MAX_TOKENS,
    overlap_tokens: int = RAG_CHUNK_OVERLAP_TOKENS,
) -> list[dict]:
    """Clean extracted PDF text and chunk it, retaining Chunk Provenance."""
    text, char_pages = clean_text_with_pages(raw)
    return chunk_text(
        text,
        min_tokens=min_tokens,
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
        char_pages=char_pages,
    )
