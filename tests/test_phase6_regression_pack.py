"""Phase 6 regression pack: prior release selection plus the Memory Brief Gold Set.

Seam (approved): one pytest selection runs the Phase 5 release command
and `tests/test_memory_brief_gold_set.py`. Stubs and fixture vectors only.
Phase 4 Memory Brief assertions stay lexical and stay in the selection.
`tests/test_play_hardening.py` stays out.

Catches a release command that drops the gold set, drops Phase 4 Brief
coverage, or rewrites the Phase 4 pack onto the embedding ranker.
Misses the full text of every play-memory case; those modules still run
when the command runs. Hybrid search, a reranker, OCR, and a Critic LLM
stay out of this selection.

CI collects this file inside `pytest -q`. The pre-release command is
`phase6_regression_command()`, copied in `docs/ai/baseline.md`.
"""

from __future__ import annotations

from pathlib import Path

from tests.test_phase5_regression_pack import PHASE5_REGRESSION_PACK, REQUIRED_PACK_PATHS

# Same order constraint as the Phase 5 pack: Alembic fileConfig in play tests
# disables loggers created at import, and these modules do not re-arm capture.
_LOG_SENSITIVE_BEFORE_PLAY = (
    "tests/test_rag_typed_retrieval.py",
    "tests/test_rag_legacy_index.py",
    "tests/test_play_query_intent.py",
)

PHASE6_REGRESSION_PACK: tuple[str, ...] = (
    *PHASE5_REGRESSION_PACK,
    "tests/test_memory_brief_gold_set.py",
)

_PHASE4_LEXICAL_ANCHORS = (
    "def test_older_relevant_memory_entry_outranks_recent_noise",
    "def test_opening_memory_brief_recalls_the_relevant_entry",
    "def test_other_player_turn_omits_character_private_knowledge",
    "select_memory_brief(",
)

_PLAY_MEMORY_ANCHORS = (
    "def test_character_private_not_in_other_player_filtered_context",
    "def test_gm_turn_brief_recalls_memory_outside_the_chronological_window",
    "def test_ranked_private_memory_outside_the_window_is_still_scrubbed",
)


def phase6_regression_command() -> str:
    paths = " ".join(PHASE6_REGRESSION_PACK)
    return f"python -m pytest {paths} -q"


def test_phase6_pack_selects_prior_release_and_memory_brief_gold_set():
    selection = list(PHASE6_REGRESSION_PACK)
    assert list(PHASE5_REGRESSION_PACK) == selection[:-1]
    assert selection[-1] == "tests/test_memory_brief_gold_set.py"
    assert REQUIRED_PACK_PATHS <= set(selection)
    assert "tests/test_phase4_regression_pack.py" in selection
    assert "tests/test_play_memory.py" in selection
    assert "tests/test_play_hardening.py" not in selection

    root = Path(__file__).resolve().parents[1]
    for rel in PHASE6_REGRESSION_PACK:
        assert (root / rel).is_file()

    baseline = (root / "docs" / "ai" / "baseline.md").read_text(encoding="utf-8")
    command = phase6_regression_command()
    assert command in baseline
    assert "tests/test_memory_brief_gold_set.py" in command
    phase6 = baseline.split("## Phase 6 acceptance", 1)[1]
    assert command in phase6
    assert "Memory Brief Gold Set" in phase6
    for still_out in ("hybrid", "OCR", "Critic"):
        assert still_out in phase6


def test_log_sensitive_retrieval_modules_run_before_play_suites():
    pack = list(PHASE6_REGRESSION_PACK)
    first_later_play = next(
        index
        for index, path in enumerate(pack)
        if path.startswith("tests/test_play_") and not path.endswith("test_play_query_intent.py")
    )
    for path in _LOG_SENSITIVE_BEFORE_PLAY:
        assert pack.index(path) < first_later_play


def test_phase4_memory_brief_assertions_stay_lexical():
    root = Path(__file__).resolve().parents[1]
    phase4 = (root / "tests" / "test_phase4_regression_pack.py").read_text(encoding="utf-8")
    play_memory = (root / "tests" / "test_play_memory.py").read_text(encoding="utf-8")

    for anchor in _PHASE4_LEXICAL_ANCHORS:
        assert anchor in phase4
    assert "rank_memory_brief_by_embedding" not in phase4
    assert "memory_brief_gold" not in phase4

    for anchor in _PLAY_MEMORY_ANCHORS:
        assert anchor in play_memory
    assert "rank_memory_brief_by_embedding" not in play_memory
    assert "memory_brief_gold" not in play_memory
