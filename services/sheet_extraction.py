"""Extract and parse character sheet PDFs for campaign context."""

import json
import logging
import re

import fitz

from services.document_authority import claims_authority, without_authority
from services.llm_client import complete, is_configured, model_lite
from services.prompt_templates import DOCUMENT_DIRECTIVE_POLICY, wrap_sheet_text

logger = logging.getLogger(__name__)

MAX_PROMPT_CHARS = 8000

EMPTY_SHEET = {
    "name": "Unknown",
    "class": "",
    "level": "",
    "abilities": "",
    "equipment": "",
    "backstory": "",
    "raw_excerpt": "",
    "ability_scores": {},
    "skills": {},
    "modifiers": {},
}


def extract_pdf_text(file_path: str) -> str:
    try:
        parts: list[str] = []
        with fitz.open(file_path) as doc:
            for page_num in range(len(doc)):
                page = doc.load_page(page_num)
                parts.append(page.get_text())
        return "\n".join(parts).strip()
    except Exception as exc:
        logger.error("Sheet text extraction failed: %s", exc)
        return ""


def _parse_json_response(text: str) -> dict:
    text = (text or "").strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _as_int_map(raw) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for key, val in raw.items():
        k = str(key).strip()
        if not k:
            continue
        try:
            out[k] = int(val)
        except (TypeError, ValueError):
            m = re.search(r"-?\d+", str(val))
            if m:
                out[k] = int(m.group(0))
    return out


def _as_skill_map(raw) -> dict[str, dict]:
    """Normalize skills to {name: {ability?, modifier?}}."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict] = {}
    for key, val in raw.items():
        name = str(key).strip()
        if not name:
            continue
        if isinstance(val, dict):
            entry: dict = {}
            if val.get("ability"):
                entry["ability"] = str(val["ability"]).strip()
            mod = val.get("modifier")
            if mod is None:
                mod = val.get("bonus")
            if mod is not None:
                try:
                    entry["modifier"] = int(mod)
                except (TypeError, ValueError):
                    pass
            out[name] = entry
        else:
            try:
                out[name] = {"modifier": int(val)}
            except (TypeError, ValueError):
                out[name] = {}
    return out


def normalize_sheet_structure(sheet: dict | None) -> dict:
    """Ensure typed mechanical fields exist alongside text blobs."""
    data = dict(EMPTY_SHEET)
    if not isinstance(sheet, dict):
        return data
    for key in ("name", "class", "level", "abilities", "equipment", "backstory", "raw_excerpt"):
        if sheet.get(key) is not None:
            data[key] = sheet[key] if not isinstance(sheet[key], str) else sheet[key]
    data["ability_scores"] = _as_int_map(
        sheet.get("ability_scores") or sheet.get("abilities_scores") or {}
    )
    # If abilities was a dict of scores, promote it
    if not data["ability_scores"] and isinstance(sheet.get("abilities"), dict):
        data["ability_scores"] = _as_int_map(sheet["abilities"])
        data["abilities"] = json.dumps(sheet["abilities"], ensure_ascii=False)
    data["skills"] = _as_skill_map(sheet.get("skills") or {})
    mods = _as_int_map(sheet.get("modifiers") or {})
    # Derive ability modifiers from scores when missing (dnd-style floor((score-10)/2))
    for ability, score in data["ability_scores"].items():
        key = f"{ability}_mod" if not ability.lower().endswith("_mod") else ability
        short = ability[:3].upper() if len(ability) > 3 else ability.upper()
        if ability not in mods and short not in mods and key not in mods:
            mods[ability] = (int(score) - 10) // 2
    data["modifiers"] = mods
    return data


def parse_character_sheet(text: str, system_preset: str | None = None) -> dict:
    """Parse extracted sheet text into structured fields."""
    excerpt = (text or "")[:12000]
    if not excerpt.strip():
        return dict(EMPTY_SHEET)

    if not is_configured():
        return normalize_sheet_structure(
            {
                "name": "Player Character",
                "class": "",
                "level": "",
                "abilities": "",
                "equipment": "",
                "backstory": excerpt[:2000],
                "raw_excerpt": excerpt[:3000],
            }
        )

    prompt = f"""Extract character sheet data from this RPG character sheet text.
System preset: {system_preset or "generic"}
{DOCUMENT_DIRECTIVE_POLICY}

Return ONLY valid JSON with keys:
name, class, level, abilities, equipment, backstory, raw_excerpt,
ability_scores, skills, modifiers

- ability_scores: object of ability name → integer score (e.g. {{"STR": 16, "DEX": 14}} or full names)
- skills: object of skill name → {{"ability": "Wisdom", "modifier": 5}} (modifier = total bonus to roll)
- modifiers: object of ability/skill shorthand → integer modifier when known
- abilities/equipment/backstory: short prose strings for leftover free text
- Use empty strings / empty objects for missing fields
- raw_excerpt: short summary of key stats (max 500 chars)

{wrap_sheet_text(excerpt)}
"""
    try:
        text = complete(prompt, model=model_lite(), temperature=0.2)
        parsed = _parse_json_response(text)
        if isinstance(parsed, dict) and claims_authority(parsed):
            parsed = without_authority(parsed)
        name = parsed.get("name") if isinstance(parsed, dict) else None
        if isinstance(name, str) and name.strip():
            parsed.setdefault("raw_excerpt", excerpt[:500])
            return normalize_sheet_structure(parsed)
    except Exception as exc:
        logger.warning("9router sheet parse failed: %s", exc)

    return normalize_sheet_structure(
        {
            "name": "Player Character",
            "class": "",
            "level": "",
            "abilities": "",
            "equipment": "",
            "backstory": excerpt[:2000],
            "raw_excerpt": excerpt[:3000],
        }
    )


def format_sheets_for_prompt(sheets: list[dict]) -> str:
    """Format player characters block for campaign prompts."""
    if not sheets:
        return ""

    lines = ["## PLAYER CHARACTERS", ""]
    for i, sheet in enumerate(sheets, 1):
        sheet = normalize_sheet_structure(sheet)
        name = sheet.get("name") or f"Player {i}"
        lines.append(f"### {name}")
        for key in ("class", "level", "abilities", "equipment", "backstory"):
            val = sheet.get(key)
            if val:
                label = key.replace("_", " ").title()
                lines.append(f"- **{label}**: {val}")
        if sheet.get("ability_scores"):
            lines.append(f"- **Ability Scores**: {json.dumps(sheet['ability_scores'], ensure_ascii=False)}")
        if sheet.get("skills"):
            lines.append(f"- **Skills**: {json.dumps(sheet['skills'], ensure_ascii=False)}")
        if sheet.get("modifiers"):
            lines.append(f"- **Modifiers**: {json.dumps(sheet['modifiers'], ensure_ascii=False)}")
        excerpt = sheet.get("raw_excerpt")
        if excerpt and not sheet.get("backstory"):
            lines.append(f"- **Notes**: {excerpt}")
        lines.append("")

    block = "\n".join(lines)
    if len(block) > MAX_PROMPT_CHARS:
        return block[:MAX_PROMPT_CHARS] + "\n...(truncated)"
    return block


def extract_character_names(sheets: list[dict]) -> list[str]:
    names = []
    for sheet in sheets:
        name = (sheet.get("name") or "").strip()
        if name and name.lower() not in ("unknown", "player character"):
            names.append(name)
    return names


def memories_brief_for_prompt(memories: list[dict] | None, *, limit: int = 12) -> list[dict]:
    """Compact memory rows for the live GM prompt."""
    out: list[dict] = []
    for m in memories or []:
        if not isinstance(m, dict):
            continue
        content = (m.get("content") or "").strip()
        if not content:
            continue
        kind = m.get("kind") or "observed"
        if kind not in ("observed", "hypothesis", "secret"):
            kind = "observed"
        prefix = "[hypothesis] " if kind == "hypothesis" else ""
        shown = f"{prefix}{content}"[:400]
        out.append(
            {
                "scope": m.get("scope"),
                "character_id": m.get("character_id"),
                "kind": kind,
                "content": shown,
            }
        )
        if len(out) >= limit:
            break
    return out
