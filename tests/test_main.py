"""Tests for the unified launcher entry point."""

from unittest.mock import patch

from src.main import LauncherApp, _pick_highest_reasoning_effort, parse_args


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
