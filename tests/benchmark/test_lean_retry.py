"""Tests for src.benchmark.lean_retry helpers."""

import json
from pathlib import Path

from src.benchmark.lean_retry import (
    MAX_LEAN_AGENT_TURNS,
    lake_failure_excerpt,
    lean_build_success,
    load_run_metrics,
    retry_prompt_after_failed_lean,
)


def test_max_turns_is_three() -> None:
    assert MAX_LEAN_AGENT_TURNS == 3


def test_lean_build_success_reads_metrics_flag() -> None:
    assert lean_build_success({"lean": {"lean_build_success": True}}) is True
    assert lean_build_success({"lean": {"lean_build_success": False}}) is False
    assert lean_build_success(None) is False


def test_lake_failure_excerpt_reads_pipeline_stages(tmp_path: Path) -> None:
    ws = tmp_path / "run_001"
    results = ws / "results"
    results.mkdir(parents=True)

    payload = {
        "summary": {"lake_passed": False},
        "stages": [
            {
                "stage": "cargo_build",
                "exit_code": 0,
                "stdout": "ok",
                "stderr": "",
            },
            {
                "stage": "lake_build",
                "exit_code": 1,
                "stdout": "",
                "stderr": "error: unknown identifier core_models.num.Impl_6.MAX",
            },
        ],
    }
    (results / "pipeline_stages.json").write_text(json.dumps(payload), encoding="utf-8")

    excerpt = lake_failure_excerpt(ws)
    assert "unknown identifier" in excerpt


def test_load_run_metrics_reads_file(tmp_path: Path) -> None:
    ws = tmp_path / "w"
    (ws / "results").mkdir(parents=True)
    (ws / "results" / "metrics.json").write_text(
        json.dumps({"lean": {"lean_build_success": True}}),
        encoding="utf-8",
    )
    m = load_run_metrics(ws)
    assert m is not None
    assert lean_build_success(m) is True


def test_retry_prompt_mentions_hax_recovery_and_excerpt(tmp_path: Path) -> None:
    ws = tmp_path / "run_002"
    results = ws / "results"
    results.mkdir(parents=True)

    payload = {
        "stages": [
            {
                "stage": "lake_build",
                "exit_code": 1,
                "stdout": "",
                "stderr": "error: unsupported metavariable goals",
            }
        ]
    }
    (results / "pipeline_stages.json").write_text(json.dumps(payload), encoding="utf-8")

    prompt = retry_prompt_after_failed_lean(ws, attempt=2, max_attempts=3)
    assert "Start retry turn 2/3" in prompt
    assert "Return to STAGE 4 (ADD HAX ANNOTATIONS)" in prompt
    assert "unsupported metavariable goals" in prompt
