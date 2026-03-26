"""Tests for the unified launcher entry point."""

import json
from pathlib import Path
from unittest.mock import patch

from src.main import (
    LauncherApp,
    _format_run_summary,
    _lake_failure_excerpt,
    _lean_build_success,
    _next_run_index,
    _pick_highest_reasoning_effort,
    _retry_prompt_after_failed_lean,
    _status_label,
    parse_args,
)


def test_parse_args_defaults_to_launcher_mode() -> None:
    """No CLI flags should leave the app in launcher mode."""
    args = parse_args([])

    assert getattr(args, "command", None) is None
    assert args.benchmark_tui is False
    assert args.config_tui is False


def test_parse_args_supports_direct_config_tui() -> None:
    """The direct config TUI flag should parse cleanly."""
    args = parse_args(["--config-tui"])

    assert args.config_tui is True


def test_launcher_benchmark_action_exits_with_benchmark_selection() -> None:
    """The launcher should return the benchmark selection when requested."""
    app = LauncherApp()

    with patch.object(app, "exit") as exit_mock:
        app.action_open_benchmark()

    exit_mock.assert_called_once_with("benchmark")


def test_launcher_config_action_exits_with_config_selection() -> None:
    """The launcher should return the config selection when requested."""
    app = LauncherApp()

    with patch.object(app, "exit") as exit_mock:
        app.action_open_config()

    exit_mock.assert_called_once_with("config")


def test_pick_highest_reasoning_effort_prefers_highest_supported() -> None:
    selected = _pick_highest_reasoning_effort(["low", "medium", "high"], "medium")
    assert selected == "high"


def test_pick_highest_reasoning_effort_falls_back_to_default() -> None:
    selected = _pick_highest_reasoning_effort([], "medium")
    assert selected == "medium"


def test_next_run_index_starts_at_one_when_batch_is_missing(tmp_path: Path) -> None:
    missing_batch = tmp_path / "does-not-exist"

    assert _next_run_index(missing_batch) == 1


def test_next_run_index_continues_after_existing_runs(tmp_path: Path) -> None:
    batch = tmp_path / "prime" / "gpt-5.3-codex"
    (batch / "run_001").mkdir(parents=True)
    (batch / "run_002").mkdir(parents=True)
    (batch / "run_003").mkdir(parents=True)
    (batch / "misc").mkdir(parents=True)
    (batch / "run_old.txt").write_text("ignore", encoding="utf-8")

    assert _next_run_index(batch) == 4


def test_status_label_detects_timeout() -> None:
    assert _status_label("Timeout after 1200.0s waiting for session.idle") == "timeout"


def test_format_run_summary_reads_compact_metrics(tmp_path: Path) -> None:
    ws = tmp_path / "run_001"
    results = ws / "results"
    results.mkdir(parents=True)

    payload = {
        "pipeline": {
            "build_passed": True,
            "tests_passed_once": False,
            "hax_passed": True,
            "lake_passed": True,
        },
        "lean": {"lean_valid": True},
        "scoring": {"quality": 0.321, "score": 0.213},
        "coverage": {"coverage": 0.75},
        "tokens": {"tokens_total": 4242},
    }
    (results / "metrics.json").write_text(json.dumps(payload), encoding="utf-8")

    summary = _format_run_summary(ws, elapsed_seconds=12.34, session_error=None)

    assert "status=ok" in summary
    assert "t=12.3s" in summary
    assert "steps[b:Y t:N h:Y l:Y]" in summary
    assert "lean:Y" in summary
    assert "q=0.321" in summary
    assert "s=0.213" in summary
    assert "cov=0.750" in summary
    assert "tok=4242" in summary


def test_format_run_summary_without_metrics_includes_error(tmp_path: Path) -> None:
    ws = tmp_path / "run_002"
    ws.mkdir(parents=True)

    summary = _format_run_summary(
        ws,
        elapsed_seconds=45.6,
        session_error="Timeout after 1200.0s waiting for session.idle",
    )

    assert "status=timeout" in summary
    assert "metrics=missing" in summary
    assert "Timeout after 1200.0s waiting for session.idle" in summary


def test_lean_build_success_reads_metrics_flag() -> None:
    assert _lean_build_success({"lean": {"lean_build_success": True}}) is True
    assert _lean_build_success({"lean": {"lean_build_success": False}}) is False
    assert _lean_build_success(None) is False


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

    excerpt = _lake_failure_excerpt(ws)
    assert "unknown identifier" in excerpt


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

    prompt = _retry_prompt_after_failed_lean(ws, attempt=2, max_attempts=3)
    assert "Start retry turn 2/3" in prompt
    assert "Return to STAGE 4 (ADD HAX ANNOTATIONS)" in prompt
    assert "unsupported metavariable goals" in prompt
