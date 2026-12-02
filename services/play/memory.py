"""Session, campaign, and character-private memory layers."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime

from database import SessionLocal
from models.entities import Memory

SCOPES = ("session", "campaign", "character_private")
DEFAULT_MEMORY_MAX_CHARS = 2000


def memory_max_chars() -> int:
    """Configurable text cap for one memory write. Invalid values use the default."""
    raw = (os.getenv("MEMORY_MAX_CHARS") or "").strip()
    if not raw:
        return DEFAULT_MEMORY_MAX_CHARS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MEMORY_MAX_CHARS
    if value < 1:
        return DEFAULT_MEMORY_MAX_CHARS
    return value


class MemoryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _to_dict(row: Memory) -> dict:
    try:
        payload = json.loads(row.content_json or "{}")
    except json.JSONDecodeError:
        payload = {"text": row.content_json}
    content = payload.get("text") if isinstance(payload, dict) else str(payload)
    if content is None and isinstance(payload, dict):
        content = json.dumps(payload, ensure_ascii=False)
    out = {
        "id": row.id,
        "campaign_id": row.campaign_id,
        "game_session_id": row.game_session_id,
        "scope": row.scope,
        "character_id": row.character_id,
        "content": content or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    # Kind labels trust only. Scope decides who can see the row.
    if isinstance(payload, dict):
        kind = payload.get("kind")
        if isinstance(kind, str) and kind.strip():
            out["kind"] = kind.strip()
    return out


def write_memory(
    *,
    campaign_id: str,
    scope: str,
    content: str,
    game_session_id: str | None = None,
    character_id: str | None = None,
    kind: str | None = None,
    db=None,
) -> dict:
    scope = (scope or "").strip()
    if scope not in SCOPES:
        raise MemoryError("invalid", f"scope must be one of {SCOPES}")
    if scope == "character_private" and not character_id:
        raise MemoryError("invalid", "character_private memories require character_id")
    if scope == "session" and not game_session_id:
        raise MemoryError("invalid", "session memories require game_session_id")
    text = content.strip() if isinstance(content, str) else ""
    if not text:
        raise MemoryError("empty_content", "Memory content must not be empty.")
    limit = memory_max_chars()
    if len(text) > limit:
        raise MemoryError(
            "content_too_long",
            f"Memory content exceeds {limit} characters.",
        )
    label = kind.strip() if isinstance(kind, str) else ""

    owns_db = db is None
    db = db or SessionLocal()
    try:
        if scope in ("session", "campaign"):
            private_rows = (
                db.query(Memory)
                .filter(
                    Memory.campaign_id == campaign_id,
                    Memory.scope == "character_private",
                )
                .all()
            )
            if reproduces_private_knowledge(text, [_to_dict(row) for row in private_rows]):
                raise MemoryError(
                    "private_leak",
                    "Shared memory must not reproduce character-private knowledge.",
                )
        row = Memory(
            campaign_id=campaign_id,
            game_session_id=game_session_id if scope == "session" else None,
            scope=scope,
            character_id=character_id if scope == "character_private" else None,
            content_json=json.dumps(
                {"text": text, **({"kind": label} if label else {})},
                ensure_ascii=False,
            ),
            created_at=datetime.utcnow(),
        )
        db.add(row)
        db.flush()
        out = _to_dict(row)
        if owns_db:
            db.commit()
        return out
    except Exception:
        if owns_db:
            db.rollback()
        raise
    finally:
        if owns_db:
            db.close()


def list_memories_for_gm(
    *,
    campaign_id: str,
    game_session_id: str | None = None,
    limit: int = 50,
    db=None,
) -> list[dict]:
    """GM may know all truths for continuity."""
    owns_db = db is None
    db = db or SessionLocal()
    try:
        q = db.query(Memory).filter(Memory.campaign_id == campaign_id)
        rows = q.order_by(Memory.created_at.desc()).limit(limit * 3).all()
        out: list[dict] = []
        for row in rows:
            if row.scope == "campaign":
                out.append(_to_dict(row))
            elif row.scope == "session" and game_session_id and row.game_session_id == game_session_id:
                out.append(_to_dict(row))
            elif row.scope == "character_private":
                out.append(_to_dict(row))
            if len(out) >= limit:
                break
        return list(reversed(out))
    finally:
        if owns_db:
            db.close()


def filter_memories_for_character(
    *,
    campaign_id: str,
    character_id: str,
    game_session_id: str | None = None,
    limit: int = 50,
    db=None,
) -> list[dict]:
    """Player-facing filter: campaign + session + only this Character's private knowledge."""
    owns_db = db is None
    db = db or SessionLocal()
    try:
        rows = (
            db.query(Memory)
            .filter(Memory.campaign_id == campaign_id)
            .order_by(Memory.created_at.desc())
            .limit(limit * 3)
            .all()
        )
        out: list[dict] = []
        for row in rows:
            if row.scope == "campaign":
                out.append(_to_dict(row))
            elif row.scope == "session" and game_session_id and row.game_session_id == game_session_id:
                out.append(_to_dict(row))
            elif row.scope == "character_private" and row.character_id == character_id:
                out.append(_to_dict(row))
            if len(out) >= limit:
                break
        return list(reversed(out))
    finally:
        if owns_db:
            db.close()


# Function words only. Distinctive content words stay so a reworded secret
# can still be recognized without treating scrub as the whole defense.
_LEAK_STOPWORDS = frozenset(
    {
        "that",
        "this",
        "with",
        "from",
        "have",
        "were",
        "they",
        "your",
        "only",
        "into",
        "over",
        "under",
        "about",
        "their",
        "there",
        "which",
        "when",
        "what",
        "where",
        "while",
        "after",
        "before",
        "again",
        "other",
        "than",
        "then",
        "also",
        "just",
        "like",
        "some",
        "such",
        "very",
        "onto",
        "upon",
        "because",
        "through",
        "between",
        "without",
        "within",
        "will",
        "would",
        "could",
        "should",
        "might",
        "must",
        "does",
        "been",
        "being",
        "each",
        "more",
        "most",
        "much",
        "many",
        "well",
        "even",
        "back",
        "down",
        "here",
        "once",
        "both",
        "something",
    }
)


def _significant_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(token) >= 4 and token not in _LEAK_STOPWORDS
    }


def _private_signatures(private_memories: list[dict]) -> list[set[str]]:
    signatures: list[set[str]] = []
    for mem in private_memories or []:
        tokens = _significant_tokens(mem.get("content") or "")
        # Shorter secrets stay on the exact-substring path.
        if len(tokens) >= 4:
            signatures.append(tokens)
    return signatures


def _sentence_reproduces_private(sentence: str, signatures: list[set[str]]) -> bool:
    found = _significant_tokens(sentence)
    for secret in signatures:
        overlap = secret & found
        if len(overlap) >= 4 and len(overlap) / len(secret) >= 0.75:
            return True
    return False


def _normalize_text(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def reproduces_private_knowledge(text: str, private_memories: list[dict]) -> bool:
    """True when text copies or restates character-private knowledge."""
    normalized = _normalize_text(text)
    if not normalized:
        return False
    for mem in private_memories or []:
        secret = _normalize_text(mem.get("content") or "")
        if len(secret) >= 12 and secret in normalized:
            return True
    return _sentence_reproduces_private(text, _private_signatures(private_memories))


def _withhold_paraphrased_private(text: str, private_memories: list[dict]) -> str:
    """Replace sentences that restate character-private knowledge in other words."""
    signatures = _private_signatures(private_memories)
    if not signatures or not text:
        return text
    parts = re.split(r"(?<=[.!?])\s+", text)
    withheld = [
        "[private knowledge withheld]"
        if _sentence_reproduces_private(part, signatures)
        else part
        for part in parts
    ]
    return " ".join(withheld)


def scrub_table_narration(narration: str, private_memories: list[dict]) -> str:
    """Scrub character-private secrets from table-wide GM narration.

    Exact substring replacement is complementary. Reworded sentences that
    still carry most of a private memory's distinctive words are withheld too.
    """
    text = narration or ""
    for mem in private_memories or []:
        secret = (mem.get("content") or "").strip()
        if len(secret) < 4:
            continue
        if secret in text:
            text = text.replace(secret, "[private knowledge withheld]")
        for token in re.findall(r"[A-Z0-9][A-Z0-9_-]{3,}", secret):
            if token in text:
                text = text.replace(token, "[redacted]")
    return _withhold_paraphrased_private(text, private_memories)


def redact_private_text(value, private_memories: list[dict]):
    """Remove raw and restated character-private text from a player-facing value.

    Scope filtering is what keeps private rows out of another character's list.
    This pass covers indirect copies: tool payloads, events, notes, and logs.
    """
    if isinstance(value, str):
        return scrub_table_narration(value, private_memories)
    if isinstance(value, list):
        return [redact_private_text(item, private_memories) for item in value]
    if isinstance(value, dict):
        return {
            key: redact_private_text(item, private_memories) for key, item in value.items()
        }
    return value


# Back-compat alias used by earlier tests/call sites
filter_public_narration = scrub_table_narration
