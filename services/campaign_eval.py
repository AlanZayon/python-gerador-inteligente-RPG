"""Heuristic quality rubric for generated campaigns."""

from __future__ import annotations

import re
from typing import Any

from services.campaign_quality import count_sessions, validate_campaign, word_count
from services.campaign_schema import canonical_complexity, planned_entity_name, spec_for
from services.job_completion import (
    blueprint_alignment_failure,
    manuscript_alignment_issues,
    plan_domain_failure,
)
from services.system_presets import get_preset

CROSS_SYSTEM_CONCEPT = "cross_system_concept"

# Distinctive mechanics of another system. Shared words (roll, skill, DC) are omitted.
# Pathfinder keeps armor class and saving throw; those phrases are not foreign there.
_DND_CONCEPTS = ("saving throw", "armor class", "challenge rating", "short rest", "long rest")
_DND_ONLY_CONCEPTS = ("challenge rating", "short rest", "long rest")
_GURPS_CONCEPTS = ("character points", "3d6 roll-under", "roll 3d6 under")
_FOREIGN_CONCEPTS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "gurps": (("D&D 5e", _DND_CONCEPTS),),
    "dnd5e": (("GURPS", _GURPS_CONCEPTS),),
    "pf2e": (
        ("GURPS", _GURPS_CONCEPTS),
        ("D&D 5e", _DND_ONLY_CONCEPTS),
    ),
    "coc": (
        ("D&D 5e", _DND_CONCEPTS),
        ("GURPS", _GURPS_CONCEPTS),
    ),
    "blood_honor": (
        ("D&D 5e", _DND_CONCEPTS),
        ("GURPS", _GURPS_CONCEPTS),
    ),
    "fragged": (
        ("D&D 5e", _DND_CONCEPTS),
        ("GURPS", _GURPS_CONCEPTS),
    ),
}

CATEGORIES = (
    "narrative",
    "gameplay",
    "npcs",
    "world",
    "content",
    "consistency",
    "gm_utility",
)
WEIGHTS = {
    "narrative": 1.2,
    "gameplay": 1.2,
    "npcs": 1.0,
    "world": 1.0,
    "content": 0.8,
    "consistency": 1.3,
    "gm_utility": 1.1,
}
OVERALL_THRESHOLD = 7.5
CATEGORY_FLOOR = 6.0

_GENERIC = (
    "ancient evil",
    "dark lord",
    "the tavern",
    "chosen one",
    "mysterious stranger",
    "forgotten ruins",
)
_SESSION_HEADING = re.compile(r"(?im)^##\s+session\s+(\d+)\b")
_CHOICE_RE = re.compile(
    r"\b(if the players|if they|alternatively|or they may|player choice|consequence)\b",
    re.I,
)
_CHECK_RE = re.compile(r"\b(DC\s*\d+|difficulty|3d6|roll|check|skill|resource)\b", re.I)
_NPC_FIELD_RE = re.compile(r"\b(want|goal|secret|role|motive)\b", re.I)
_PAREN_RE = re.compile(r"\s*\([^)]*\)")


def _clamp(score: float) -> float:
    return round(max(0.0, min(10.0, score)), 2)


def canonical_name(name: str) -> str:
    cleaned = _PAREN_RE.sub(" ", name or "")
    return re.sub(r"\s+", " ", cleaned).strip(" -–—")


def _name_in_text(name: str, lower: str) -> bool:
    raw = (name or "").strip()
    if not raw:
        return False
    if raw.lower() in lower:
        return True
    core = canonical_name(raw).lower()
    if core and core in lower:
        return True
    token = re.split(r"[\s(/,]", raw, maxsplit=1)[0].lower()
    if len(token) >= 4 and re.search(rf"\b{re.escape(token)}\b", lower):
        return True
    return False


def _state_names(state: dict[str, Any] | None) -> list[str]:
    if not state:
        return []
    names: list[str] = []
    for key in ("npcs", "factions", "locations", "fronts"):
        for item in state.get(key) or []:
            name = planned_entity_name(item)
            if name:
                names.append(name)
    names.extend(t for t in (state.get("grounded_terms") or []) if str(t).strip())
    return names


def evaluate_rubric(
    markdown: str,
    *,
    complexity: str,
    state: dict[str, Any] | None = None,
    key_terms: list[str] | None = None,
) -> dict[str, Any]:
    spec = spec_for(complexity)
    text = markdown or ""
    lower = text.lower()
    wc = word_count(text)
    sessions = count_sessions(text)
    lo_s, _hi = spec["sessions"]
    names = _state_names(state)
    terms = [t for t in (key_terms or [])]
    if state:
        terms.extend(state.get("grounded_terms") or [])

    narrative = 6.0
    if re.search(r"\b(stake|conflict|premise|theme)\b", lower):
        narrative += 1.0
    if sessions >= lo_s:
        narrative += 1.0
    if re.search(r"\b(escalat|consequence|clock|front)\b", lower):
        narrative += 1.2
    if len(re.findall(r"^##\s+", text, re.M)) >= 6:
        narrative += 0.6

    gameplay = 5.0
    gameplay += min(3.0, len(_CHOICE_RE.findall(text)) * 0.5)
    if re.search(r"\b(stealth|social|negotiat|investigate|talk|sneak)\b", lower):
        gameplay += 1.2
    if re.search(r"\b(fail|if they refuse|if they fail)\b", lower):
        gameplay += 0.8

    npc_score = 4.5
    npc_score += min(3.0, len(re.findall(r"^###\s+", text, re.M)) * 0.35)
    npc_score += min(2.0, len(_NPC_FIELD_RE.findall(text)) * 0.15)
    if state and len(state.get("npcs") or []) >= spec["min_npcs"]:
        npc_score += 0.8

    world = 5.0
    if state:
        if len(state.get("factions") or []) >= spec["min_factions"]:
            world += 1.5
        if len(state.get("locations") or []) >= spec["min_locations"]:
            world += 1.2
        if len(state.get("fronts") or []) >= spec["min_fronts"]:
            world += 1.0
    grounded = sum(1 for t in terms if t.lower() in lower)
    if terms:
        world += min(2.0, 2.0 * grounded / max(1, min(6, len(terms))))

    content = 5.0
    ratio = wc / max(1, spec["word_target"])
    content += 2.5 if ratio >= 1 else (1.2 if ratio >= 0.7 else 0)
    content -= sum(1 for phrase in _GENERIC if phrase in lower) * 0.7
    if names:
        reused = sum(1 for n in names if _name_in_text(n, lower))
        content += min(2.0, 2.0 * reused / max(3, len(names)))

    consistency = 7.0
    if names:
        missing = [n for n in names[:12] if not _name_in_text(n, lower)]
        consistency -= min(4.0, len(missing) * 0.5)
    if sessions < lo_s:
        consistency -= 1.5

    gm_utility = 5.0
    gm_utility += min(2.5, len(_CHECK_RE.findall(text)) * 0.15)
    if re.search(r"\b(objective|gm note|if the players)\b", lower):
        gm_utility += 1.2
    if re.search(r"\b(treasure|reward|clue)\b", lower):
        gm_utility += 0.8
    if re.search(r"^###\s+", text, re.M):
        gm_utility += 0.6

    scores = {
        "narrative": _clamp(narrative),
        "gameplay": _clamp(gameplay),
        "npcs": _clamp(npc_score),
        "world": _clamp(world),
        "content": _clamp(content),
        "consistency": _clamp(consistency),
        "gm_utility": _clamp(gm_utility),
    }
    weight_sum = sum(WEIGHTS[c] for c in CATEGORIES)
    overall = _clamp(sum(scores[c] * WEIGHTS[c] for c in CATEGORIES) / weight_sum)
    issues = [f"{c} {scores[c]:.1f} < {CATEGORY_FLOOR}" for c in CATEGORIES if scores[c] < CATEGORY_FLOOR]
    if overall < OVERALL_THRESHOLD:
        issues.append(f"overall {overall:.2f} < {OVERALL_THRESHOLD}")
    weak = [c for c in CATEGORIES if scores[c] < OVERALL_THRESHOLD]
    passed = overall >= OVERALL_THRESHOLD and all(scores[c] >= CATEGORY_FLOOR for c in CATEGORIES)
    return {
        "scores": scores,
        "overall": overall,
        "passed": passed,
        "issues": issues,
        "weak_categories": weak,
        "complexity": canonical_complexity(complexity),
        "word_count": wc,
        "session_count": sessions,
        "threshold": OVERALL_THRESHOLD,
    }


def rubric_as_100(result: dict[str, Any]) -> int:
    return int(round(float(result.get("overall") or 0) * 10))


def _duplicate_planned_names(plan: dict[str, Any] | None) -> list[str]:
    if not isinstance(plan, dict):
        return []
    issues: list[str] = []
    seen: set[str] = set()
    for key in ("npcs", "factions", "locations", "fronts"):
        for item in plan.get(key) or []:
            name = planned_entity_name(item)
            if not name:
                continue
            token = name.casefold()
            issue = f"Planned name is duplicated: {name}"
            if token in seen:
                if issue not in issues:
                    issues.append(issue)
            else:
                seen.add(token)
    return issues


def _internal_consistency_issues(plan: dict[str, Any] | None, manuscript: str) -> list[str]:
    issues = _duplicate_planned_names(plan)
    numbers = [int(match) for match in _SESSION_HEADING.findall(manuscript or "")]
    repeated: list[int] = []
    seen_numbers: set[int] = set()
    for number in numbers:
        if number in seen_numbers and number not in repeated:
            repeated.append(number)
        seen_numbers.add(number)
    issues.extend(f"Manuscript repeats session {number}" for number in repeated)
    if numbers and numbers != sorted(numbers):
        issues.append("Manuscript session headings are out of order")
    return issues


def _tracked_terms(plan: dict[str, Any] | None, key_terms: list[str] | None) -> list[str]:
    """key_terms and grounded_terms, de-duplicated. Overlap is not entailment."""
    raw: list[Any] = list(key_terms or [])
    if isinstance(plan, dict):
        raw.extend(plan.get("grounded_terms") or [])
    terms: list[str] = []
    seen: set[str] = set()
    for term in raw:
        text = str(term or "").strip()
        if len(text) <= 3:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        terms.append(text)
    return terms


def _cross_system_hits(manuscript: str, system_preset: str | None) -> list[tuple[str, str]]:
    groups = _FOREIGN_CONCEPTS.get((system_preset or "").strip().lower())
    if not groups:
        return []
    lower = (manuscript or "").lower()
    hits: list[tuple[str, str]] = []
    for label, phrases in groups:
        for phrase in phrases:
            if phrase in lower:
                hits.append((label, phrase))
    return hits


def _blueprint_prose(plan: dict[str, Any] | None) -> str:
    """Flatten Campaign Blueprint text fields for the cross-system scan."""
    if not isinstance(plan, dict):
        return ""
    chunks: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            chunks.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(plan)
    return "\n".join(chunks)


def _cross_system_gate(
    manuscript: str,
    system_preset: str | None,
    plan: dict[str, Any] | None = None,
) -> tuple[dict[str, str] | None, list[str]]:
    manuscript_hits = _cross_system_hits(manuscript, system_preset)
    blueprint_hits = _cross_system_hits(_blueprint_prose(plan), system_preset)
    if not manuscript_hits and not blueprint_hits:
        return None, []
    preset_name = get_preset(system_preset)["name"]
    issues = [
        f"{label} concept in a {preset_name} manuscript: {phrase}"
        for label, phrase in manuscript_hits
    ]
    issues.extend(
        f"{label} concept in a {preset_name} Campaign Blueprint: {phrase}"
        for label, phrase in blueprint_hits
    )
    if manuscript_hits:
        label = manuscript_hits[0][0]
        message = (
            f"Manuscript uses {label} concepts that contradict the {preset_name} preset; "
            "the Job cannot be completed"
        )
    else:
        label = blueprint_hits[0][0]
        message = (
            f"Campaign Blueprint uses {label} concepts that contradict the {preset_name} preset; "
            "the Job cannot be completed"
        )
    return {"code": CROSS_SYSTEM_CONCEPT, "message": message}, issues


def evaluate_layered(
    manuscript: str,
    *,
    plan: dict[str, Any] | None = None,
    complexity: str = "simples",
    system_preset: str | None = None,
    key_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Report generation dimensions separately from critical hard gates."""
    rubric = evaluate_rubric(
        manuscript,
        complexity=complexity,
        state=plan if isinstance(plan, dict) else None,
        key_terms=key_terms,
    )
    gates: list[dict[str, str]] = []
    domain = plan_domain_failure(plan)
    if domain:
        code, message = domain
        gates.append({"code": code, "message": message})
    alignment = blueprint_alignment_failure(plan, manuscript)
    if alignment:
        code, message = alignment
        gates.append({"code": code, "message": message})
    cross_gate, cross_issues = _cross_system_gate(manuscript, system_preset, plan)
    if cross_gate:
        gates.append(cross_gate)
    lower = (manuscript or "").lower()
    tracked = _tracked_terms(plan, key_terms)
    present = [term for term in tracked if term.lower() in lower]
    absent = [term for term in tracked if term.lower() not in lower]
    _passed, structural, _score = validate_campaign(manuscript or "", complexity)
    structure_issues = [issue for issue in structural if "source book" not in issue]
    return {
        "dimensions": {
            "structure": {"issues": structure_issues},
            "internal_consistency": {
                "issues": _internal_consistency_issues(plan, manuscript),
            },
            "book_faithfulness": {
                "issues": cross_issues,
                "terms_present": present,
                "terms_absent": absent,
                "asserts_book_fact": False,
            },
            "blueprint_faithfulness": {
                "issues": manuscript_alignment_issues(plan, manuscript),
            },
            "narrative_quality": {
                "score": rubric["scores"]["narrative"],
                "hard_gate": False,
            },
        },
        "hard_gates": gates,
        "hard_failed": bool(gates),
    }


def format_rubric_report(result: dict[str, Any]) -> str:
    lines = [f"{cat.capitalize():<14} {result['scores'][cat]:.1f}/10" for cat in CATEGORIES]
    lines.append(f"{'Overall':<14} {result['overall']:.2f}/10")
    return "\n".join(lines)
