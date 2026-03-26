"""Tests for the unified launcher entry point."""

from pathlib import Path
from unittest.mock import patch

from src.main import LauncherApp, _next_run_index, _pick_highest_reasoning_effort, parse_args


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
