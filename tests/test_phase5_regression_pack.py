"""Phase 5 regression pack: Phases 1–4 stay closed, and observability stays measurable.

Seam (approved): one pytest selection runs the Phase 1–4 regression packs
plus Turn Trace smoke, Retrieval Gold Set checks, Job generation trace, and
trace non-leakage. Stubs only. Older suites are not edited here.

CI collects this file inside `pytest -q`. The pre-release command is
`phase5_regression_command()`, copied in `docs/ai/baseline.md`.
`tests/test_play_hardening.py` stays out of this selection: its `gm_turn`
assertion is unchanged and still runs under `pytest -q`, and it fails when
that module is ordered after other play tests.
"""

from __future__ import annotations

from pathlib import Path

# Ordered selection. Log-reading retrieval modules stay ahead of play suites:
# Alembic fileConfig in play tests disables loggers created at import, and
# those retrieval modules do not re-arm capture. Do not drop them to go green.
PHASE5_REGRESSION_PACK: tuple[str, ...] = (
    "tests/test_rag_typed_retrieval.py",
    "tests/test_rag_legacy_index.py",
    "tests/test_play_query_intent.py",
    "tests/test_rag_chunking.py",
    "tests/test_rag_indexer.py",
    "tests/test_rag_retrieval.py",
    "tests/test_play_gm_retrieval_weak.py",
    "tests/test_play_blueprint_brief.py",
    "tests/test_play_entity_registry.py",
    "tests/test_play_patch_rules.py",
    "tests/test_play_dc_observability.py",
    "tests/test_job_blueprint_completion.py",
    "tests/test_play_create_campaign.py",
    "tests/test_play_combat.py",
    "tests/test_play_roll_call.py",
    "tests/test_play_sessions.py",
    "tests/test_play_memory.py",
    "tests/test_phase3_regression_pack.py",
    "tests/test_phase4_regression_pack.py",
    "tests/test_turn_trace.py",
    "tests/test_retrieval_correlation.py",
    "tests/test_retrieval_gold_set.py",
    "tests/test_job_generation_trace.py",
    "tests/test_trace_non_leakage.py",
)

# Spec checklist. Independent of the ordered tuple above.
REQUIRED_PACK_PATHS = frozenset(
    {
        "tests/test_play_blueprint_brief.py",
        "tests/test_play_entity_registry.py",
        "tests/test_play_patch_rules.py",
        "tests/test_play_dc_observability.py",
        "tests/test_job_blueprint_completion.py",
        "tests/test_play_create_campaign.py",
        "tests/test_play_combat.py",
        "tests/test_play_roll_call.py",
        "tests/test_play_sessions.py",
        "tests/test_play_memory.py",
        "tests/test_rag_chunking.py",
        "tests/test_rag_indexer.py",
        "tests/test_rag_legacy_index.py",
        "tests/test_rag_typed_retrieval.py",
        "tests/test_rag_retrieval.py",
        "tests/test_play_gm_retrieval_weak.py",
        "tests/test_play_query_intent.py",
        "tests/test_phase3_regression_pack.py",
        "tests/test_phase4_regression_pack.py",
        "tests/test_turn_trace.py",
        "tests/test_retrieval_correlation.py",
        "tests/test_retrieval_gold_set.py",
        "tests/test_job_generation_trace.py",
        "tests/test_trace_non_leakage.py",
    }
)

_LOG_SENSITIVE_BEFORE_PLAY = (
    "tests/test_rag_typed_retrieval.py",
    "tests/test_rag_legacy_index.py",
    "tests/test_play_query_intent.py",
)


def phase5_regression_command() -> str:
    paths = " ".join(PHASE5_REGRESSION_PACK)
    return f"python -m pytest {paths} -q"


def test_phase5_pack_selects_prior_packs_and_observability_smoke():
    selection = set(PHASE5_REGRESSION_PACK)
    assert REQUIRED_PACK_PATHS <= selection
    assert "tests/test_play_hardening.py" not in selection

    root = Path(__file__).resolve().parents[1]
    for rel in PHASE5_REGRESSION_PACK:
        assert (root / rel).is_file()

    baseline = (root / "docs" / "ai" / "baseline.md").read_text(encoding="utf-8")
    assert phase5_regression_command() in baseline


def test_log_sensitive_retrieval_modules_run_before_play_suites():
    pack = list(PHASE5_REGRESSION_PACK)
    first_later_play = next(
        index
        for index, path in enumerate(pack)
        if path.startswith("tests/test_play_") and not path.endswith("test_play_query_intent.py")
    )
    for path in _LOG_SENSITIVE_BEFORE_PLAY:
        assert pack.index(path) < first_later_play
