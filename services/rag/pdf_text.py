"""PDF text extraction and cleaning — no AI, PyMuPDF only."""

import logging
import re

import fitz

logger = logging.getLogger(__name__)

# Page markers from the extractor. The marker text is removed while cleaning;
# the captured page number stays associated with the following text.
_PAGE_MARKER = re.compile(r"---\s*P[aá]gina\s+(\d+)\s*---", re.IGNORECASE)
_SPACE_RUN = re.compile(r"[ \t]+")
_NEWLINE_RUN = re.compile(r"\n{3,}")


def validate_pdf(file_path: str) -> tuple[bool, str]:
    """Check PDF is readable and within page limit (max 500)."""
    try:
        with fitz.open(file_path) as doc:
            page_count = len(doc)
        if page_count == 0:
            return False, "Empty PDF"
        if page_count > 500:
            return False, "PDF too large (max 500 pages)"
        return True, "OK"
    except Exception:
        return False, "Corrupted or unreadable PDF"


def extract_text_from_pdf(file_path: str) -> str:
    """Extract raw text from PDF, one page marker per page."""
    try:
        full_text = ""
        with fitz.open(file_path) as doc:
            for page_num in range(len(doc)):
                page = doc.load_page(page_num)
                full_text += f"\n--- Página {page_num + 1} ---\n{page.get_text()}"
        return full_text
    except Exception as exc:
        logger.error("Text extraction failed: %s", exc)
        return ""


def _apply_sub(
    text: str,
    pages: list[int | None],
    pattern: re.Pattern[str],
    repl: str,
) -> tuple[str, list[int | None]]:
    """Replace matches, keeping a page id for every surviving character."""
    out: list[str] = []
    out_pages: list[int | None] = []
    pos = 0
    for match in pattern.finditer(text):
        out.append(text[pos:match.start()])
        out_pages.extend(pages[pos:match.start()])
        out.append(repl)
        out_pages.extend([None] * len(repl))
        pos = match.end()
    out.append(text[pos:])
    out_pages.extend(pages[pos:])
    return "".join(out), out_pages


def _lines_with_char_pages(
    text: str,
    pages: list[int | None],
) -> tuple[list[str], list[list[int | None]]]:
    """Split like str.splitlines + strip, retaining pages for kept characters."""
    lines: list[str] = []
    line_pages: list[list[int | None]] = []
    if not text:
        return lines, line_pages
    offset = 0
    for part in text.splitlines(keepends=True):
        part_pages = pages[offset:offset + len(part)]
        offset += len(part)
        body = part.splitlines()
        core = body[0] if body else ""
        core_pages = part_pages[: len(core)]
        left = len(core) - len(core.lstrip())
        right = len(core.rstrip())
        lines.append(core[left:right])
        line_pages.append(core_pages[left:right])
    return lines, line_pages


def clean_text_with_pages(raw: str) -> tuple[str, list[int | None]]:
    """
    Clean extracted text and keep a source page per remaining character.

    Page markers are removed. A character's page is None when no marker
    covers it. Synthetic whitespace inserted while normalizing is also None.
    """
    text_parts: list[str] = []
    pages: list[int | None] = []
    pos = 0
    page: int | None = None
    for match in _PAGE_MARKER.finditer(raw):
        text_parts.append(raw[pos:match.start()])
        pages.extend([page] * (match.start() - pos))
        text_parts.append("\n")
        pages.append(None)
        page = int(match.group(1))
        pos = match.end()
    text_parts.append(raw[pos:])
    pages.extend([page] * (len(raw) - pos))
    text = "".join(text_parts)

    text, pages = _apply_sub(text, pages, _SPACE_RUN, " ")
    text, pages = _apply_sub(text, pages, _NEWLINE_RUN, "\n\n")

    lines, line_char_pages = _lines_with_char_pages(text, pages)
    line_counts: dict[str, int] = {}
    for line in lines:
        if 0 < len(line) <= 80:
            line_counts[line] = line_counts.get(line, 0) + 1
    boilerplate = {line for line, count in line_counts.items() if count >= 3}

    kept: list[str] = []
    kept_pages: list[int | None] = []
    for line, line_pages in zip(lines, line_char_pages):
        if not line or line in boilerplate:
            continue
        if kept:
            kept.append("\n")
            kept_pages.append(None)
        kept.append(line)
        kept_pages.extend(line_pages)

    joined = "".join(kept)
    cleaned = joined.strip()
    if cleaned != joined:
        leading = len(joined) - len(joined.lstrip())
        kept_pages = kept_pages[leading:leading + len(cleaned)]
    if len(kept_pages) != len(cleaned):
        raise RuntimeError("page map drifted from cleaned text")
    return cleaned, kept_pages


def clean_text(raw: str) -> str:
    """
    Normalize extracted PDF text for chunking.

    - Remove page markers
    - Collapse whitespace
    - Drop short lines that repeat often (likely headers/footers)
    """
    text, _pages = clean_text_with_pages(raw)
    return text
