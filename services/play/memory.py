"""Session, campaign, and character-private memory layers."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime

from database import SessionLocal
from models.entities import Campaign, Memory
from services.play.memory_conflict import find_memory_conflict

SCOPES = ("session", "campaign", "character_private")
KINDS = ("observed", "hypothesis", "secret")
DEFAULT_MEMORY_MAX_CHARS = 2000
DEFAULT_MEMORY_BRIEF_LIMIT = 12
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "for",
        "from",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "to",
        "we",
        "with",
        "you",
    }
)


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


def _campaign_state(db, game_session_id: str | None) -> dict:
    if not game_session_id:
        return {}
    from models.entities import GameSession
    from services.play.gm.state import load_state

    session = db.query(GameSession).filter(GameSession.id == game_session_id).first()
    if not session:
        return {}
    return load_state(session.state_json)


def _campaign_blueprint(db, campaign_id: str) -> dict:
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign or not campaign.blueprint_json:
        return {}
    try:
        data = json.loads(campaign.blueprint_json)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


class MemoryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _normalize_memory_text(text: str) -> str:
    """Dedup key: case-folded text with internal whitespace collapsed."""
    return re.sub(r"\s+", " ", (text or "").strip()).casefold()


def _stored_text(row: Memory) -> str:
    try:
        payload = json.loads(row.content_json or "{}")
    except json.JSONDecodeError:
        return row.content_json or ""
    if isinstance(payload, dict):
        return payload.get("text") or ""
    return str(payload)


def _has_normalized_duplicate(
    db,
    *,
    campaign_id: str,
    scope: str,
    text: str,
    game_session_id: str | None,
    character_id: str | None,
) -> bool:
    query = db.query(Memory).filter(
        Memory.campaign_id == campaign_id,
        Memory.scope == scope,
    )
    if scope == "session":
        query = query.filter(Memory.game_session_id == game_session_id)
    elif scope == "character_private":
        query = query.filter(Memory.character_id == character_id)
    needle = _normalize_memory_text(text)
    return any(
        _normalize_memory_text(_stored_text(row)) == needle for row in query.all()
    )


def _to_dict(row: Memory) -> dict:
    try:
        payload = json.loads(row.content_json or "{}")
    except json.JSONDecodeError:
        payload = {"text": row.content_json}
    content = payload.get("text") if isinstance(payload, dict) else str(payload)
    if content is None and isinstance(payload, dict):
        content = json.dumps(payload, ensure_ascii=False)
    # Kind labels trust only. Scope decides who can see the row.
    kind = payload.get("kind") if isinstance(payload, dict) else None
    if kind not in KINDS:
        kind = "observed"
    return {
        "id": row.id,
        "campaign_id": row.campaign_id,
        "game_session_id": row.game_session_id,
        "scope": row.scope,
        "character_id": row.character_id,
        "content": content or "",
        "kind": kind,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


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
    resolved_kind = "observed" if kind is None else kind
    if resolved_kind not in KINDS:
        raise MemoryError("invalid", f"kind must be one of {KINDS}")
    text = content.strip() if isinstance(content, str) else ""
    if not text:
        raise MemoryError("empty_content", "Memory content must not be empty.")
    limit = memory_max_chars()
    if len(text) > limit:
        raise MemoryError(
            "content_too_long",
            f"Memory content exceeds {limit} characters.",
        )

    stored_session_id = game_session_id if scope == "session" else None
    stored_character_id = character_id if scope == "character_private" else None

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
                    "A session or campaign Memory Entry must not reproduce Character-private knowledge.",
                )
        conflict = find_memory_conflict(
            content=text,
            blueprint=_campaign_blueprint(db, campaign_id),
            state=_campaign_state(db, game_session_id),
            kind=resolved_kind,
        )
        if conflict:
            code, message = conflict
            raise MemoryError(code, message)
        if _has_normalized_duplicate(
            db,
            campaign_id=campaign_id,
            scope=scope,
            text=text,
            game_session_id=stored_session_id,
            character_id=stored_character_id,
        ):
            raise MemoryError(
                "duplicate",
                "A matching memory already exists for this campaign, scope, and owner.",
            )
        row = Memory(
            campaign_id=campaign_id,
            game_session_id=stored_session_id,
            scope=scope,
            character_id=stored_character_id,
            content_json=json.dumps(
                {"text": text, "kind": resolved_kind},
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


def _lexical_tokens(text: str) -> set[str]:
    tokens = _TOKEN_RE.findall((text or "").casefold())
    return {token for token in tokens if len(token) >= 3 and token not in _STOPWORDS}


def _created_at_sort_key(entry: dict) -> str:
    raw = entry.get("created_at")
    if isinstance(raw, datetime):
        return raw.isoformat()
    if raw is None:
        return ""
    return str(raw)


def _blueprint_entity_names(blueprint_brief: dict | None) -> list[str]:
    """Scene labels and entity names on the Blueprint Brief. Secrets stay out."""
    if not isinstance(blueprint_brief, dict):
        return []
    names: list[str] = []
    scene = blueprint_brief.get("current_scene") or {}
    if isinstance(scene, dict):
        for key in ("name", "location"):
            raw = scene.get(key) or ""
            if isinstance(raw, str) and raw.strip():
                names.append(raw.strip())
    entities = blueprint_brief.get("relevant_entities") or {}
    if not isinstance(entities, dict):
        return names
    for key in ("npcs", "locations", "factions"):
        bucket = entities.get(key) or []
        if not isinstance(bucket, list):
            continue
        for item in bucket:
            if isinstance(item, dict):
                raw = item.get("name") or ""
            elif isinstance(item, str):
                raw = item
            else:
                raw = ""
            if isinstance(raw, str) and raw.strip():
                names.append(raw.strip())
    return names


# A quest with one of these statuses is no longer an active ranking signal.
_CLOSED_QUEST_STATUSES = frozenset(
    {
        "abandoned",
        "canceled",
        "cancelled",
        "closed",
        "complete",
        "completed",
        "done",
        "failed",
        "finished",
        "inactive",
        "resolved",
    }
)


def _quest_is_closed(quest: object) -> bool:
    if not isinstance(quest, dict):
        return False
    status = quest.get("status")
    if not isinstance(status, str) or not status.strip():
        return False
    return status.strip().casefold() in _CLOSED_QUEST_STATUSES


def _state_name_texts(campaign_state: dict | None) -> list[str]:
    """Scene, location, active quest ids and titles, and NPC flag names.

    Notes stay out. A quest with a closed status contributes neither its id
    nor its title. A quest with no status still contributes both.
    """
    if not isinstance(campaign_state, dict):
        return []
    texts: list[str] = []
    for key in ("scene", "location"):
        raw = campaign_state.get(key)
        if isinstance(raw, str) and raw.strip():
            texts.append(raw.strip())
    quests = campaign_state.get("quests") or {}
    if isinstance(quests, dict):
        for quest_id, quest in quests.items():
            if not isinstance(quest_id, str) or not quest_id.strip():
                continue
            if _quest_is_closed(quest):
                continue
            texts.append(quest_id.strip())
            if isinstance(quest, dict):
                title = quest.get("title")
                if isinstance(title, str) and title.strip():
                    texts.append(title.strip())
    flags = campaign_state.get("npc_flags") or {}
    if isinstance(flags, dict):
        for name in flags:
            if isinstance(name, str) and name.strip():
                texts.append(name.strip())
    return texts


def _memory_brief_signals(
    *,
    player_action: str,
    blueprint_brief: dict | None,
    campaign_state: dict | None,
) -> set[str]:
    signals = _lexical_tokens(player_action)
    for name in _blueprint_entity_names(blueprint_brief):
        signals |= _lexical_tokens(name)
    for text in _state_name_texts(campaign_state):
        signals |= _lexical_tokens(text)
    return signals


# Prompt Version for the Memory Brief ranker. Bump when selection changes.
# The brief body is not a Turn Trace field.
MEMORY_BRIEF_VERSION = "1"


def select_memory_brief(
    memories: list[dict] | None,
    *,
    player_action: str = "",
    blueprint_brief: dict | None = None,
    campaign_state: dict | None = None,
    limit: int = DEFAULT_MEMORY_BRIEF_LIMIT,
) -> list[dict]:
    """Rank scoped Memory Entries into a size-limited Memory Brief.

    Lexical overlap with the player action, Blueprint Brief scene and entity
    names, and hard Campaign State names outranks recency. State names are
    scene, location, active quest ids and titles, and NPC flags. A closed
    quest does not contribute. Newer created_at wins only when overlap is
    equal, then id, so order does not follow candidate input.
    No embeddings.
    """
    signals = _memory_brief_signals(
        player_action=player_action,
        blueprint_brief=blueprint_brief,
        campaign_state=campaign_state,
    )
    ranked: list[tuple[int, str, str, dict]] = []
    for entry in memories or []:
        if not isinstance(entry, dict):
            continue
        overlap = len(_lexical_tokens(entry.get("content") or "") & signals)
        ranked.append(
            (overlap, _created_at_sort_key(entry), str(entry.get("id") or ""), entry)
        )
    ranked.sort(key=lambda item: item[2])
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    size = DEFAULT_MEMORY_BRIEF_LIMIT if limit is None else limit
    if size < 1:
        return []
    return [entry for _overlap, _when, _memory_id, entry in ranked[:size]]


def _visible_to_gm(row: Memory, game_session_id: str | None) -> bool:
    """GM scopes: campaign, this GameSession, and every character-private row."""
    if row.scope == "campaign":
        return True
    if (
        row.scope == "session"
        and game_session_id
        and row.game_session_id == game_session_id
    ):
        return True
    return row.scope == "character_private"


def _visible_to_character(
    row: Memory,
    game_session_id: str | None,
    character_id: str | None,
) -> bool:
    """Character scopes: campaign, this GameSession, and this Character's private rows."""
    if row.scope == "campaign":
        return True
    if (
        row.scope == "session"
        and game_session_id
        and row.game_session_id == game_session_id
    ):
        return True
    return row.scope == "character_private" and row.character_id == character_id


def _campaign_candidate_dicts(db, campaign_id: str, include) -> list[dict]:
    """Campaign Memory Entries that pass include, with no chronological cap."""
    rows = db.query(Memory).filter(Memory.campaign_id == campaign_id).all()
    return [_to_dict(row) for row in rows if include(row)]


def list_memory_candidates_for_character(
    *,
    campaign_id: str,
    character_id: str | None,
    game_session_id: str | None = None,
    db=None,
) -> list[dict]:
    """Character-visible Memory Entries for ranking.

    Not capped at the newest chronological window. Other Characters' private
    rows and other GameSessions' session rows stay out.
    """
    owns_db = db is None
    db = db or SessionLocal()
    try:
        return _campaign_candidate_dicts(
            db,
            campaign_id,
            lambda row: _visible_to_character(row, game_session_id, character_id),
        )
    finally:
        if owns_db:
            db.close()


def ranked_memory_briefs(
    *,
    campaign_id: str,
    game_session_id: str | None,
    character_id: str | None = None,
    player_action: str = "",
    blueprint_brief: dict | None = None,
    campaign_state: dict | None = None,
    limit: int = DEFAULT_MEMORY_BRIEF_LIMIT,
    db=None,
) -> dict[str, list[dict]]:
    """One ranked selection for the GM brief and the player brief.

    The live turn passes the player action. Session opening passes empty
    action text so continuity comes from the Blueprint Brief and Campaign
    State, not the opening instruction. The player brief uses that ranking
    under the Character's scopes only.
    """
    owns_db = db is None
    db = db or SessionLocal()
    try:
        rank = {
            "player_action": player_action,
            "blueprint_brief": blueprint_brief,
            "campaign_state": campaign_state,
            "limit": limit,
        }
        return {
            "memories_gm": select_memory_brief(
                list_memory_candidates_for_gm(
                    campaign_id=campaign_id,
                    game_session_id=game_session_id,
                    db=db,
                ),
                **rank,
            ),
            "memories_player": select_memory_brief(
                list_memory_candidates_for_character(
                    campaign_id=campaign_id,
                    character_id=character_id,
                    game_session_id=game_session_id,
                    db=db,
                ),
                **rank,
            ),
        }
    finally:
        if owns_db:
            db.close()


def list_memory_candidates_for_gm(
    *,
    campaign_id: str,
    game_session_id: str | None = None,
    db=None,
) -> list[dict]:
    """GM-visible Memory Entries for ranking.

    Not capped at the newest chronological window, so an older relevant row
    can still enter the Memory Brief.
    """
    owns_db = db is None
    db = db or SessionLocal()
    try:
        return _campaign_candidate_dicts(
            db,
            campaign_id,
            lambda row: _visible_to_gm(row, game_session_id),
        )
    finally:
        if owns_db:
            db.close()


def list_character_private_candidates(
    *,
    campaign_id: str,
    game_session_id: str | None = None,
    db=None,
) -> list[dict]:
    """Every character-private Memory Entry in the uncapped GM candidate pool.

    Table scrub uses this pool so a private row older than the chronological
    window, and older than the Memory Brief, is still withheld from narration.
    """
    return [
        mem
        for mem in list_memory_candidates_for_gm(
            campaign_id=campaign_id,
            game_session_id=game_session_id,
            db=db,
        )
        if mem.get("scope") == "character_private"
    ]


def list_memories_for_gm(
    *,
    campaign_id: str,
    game_session_id: str | None = None,
    limit: int = 50,
    db=None,
) -> list[dict]:
    """GM may know all truths for continuity.

    Chronological window kept for callers that still want the old list.
    Session opening and the live GM prompt rank the wider candidate pool.
    """
    owns_db = db is None
    db = db or SessionLocal()
    try:
        q = db.query(Memory).filter(Memory.campaign_id == campaign_id)
        rows = q.order_by(Memory.created_at.desc()).limit(limit * 3).all()
        out: list[dict] = []
        for row in rows:
            if _visible_to_gm(row, game_session_id):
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
    """Chronological player window: campaign, this GameSession, and this Character's private rows.

    Play's memories_player is the ranked brief from ranked_memory_briefs.
    """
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
            if _visible_to_character(row, game_session_id, character_id):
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
