"""Tests for the unified launcher entry point."""

import json
import logging
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import pytest

from src.models.model_interface import ModelSelectionOption, SdkSelectionOption
from src.main import (
    _benchmark_batch_dir,
    LauncherApp,
    _format_run_summary,
    _next_run_index,
    _parse_model_specs,
    _pick_highest_reasoning_effort,
    _resolve_reasoning_effort,
    _status_label,
    _user_prompt_for_task,
    _write_benchmark_log_text,
    parse_args,
)
from src.benchmark.loader.predefined import PredefinedTask
from src.models.instructions.prompt import RUST_CODE_PROMPT_HAX


class FakeLogger:
    def __init__(self) -> None:
        self.logged: list[str] = []

    def info(self, _fmt: str, line: str) -> None:
        self.logged.append(line)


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


@pytest.mark.asyncio
async def test_launcher_home_screen_keeps_centered_card_styles() -> None:
    """The launcher home screen should keep its centered bordered menu styling."""
    app = LauncherApp()

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause(0.1)
        home = app.screen.query_one("#home")

        assert app.screen.styles.align_horizontal == "center"
        assert app.screen.styles.align_vertical == "middle"
        assert home.region.width == 72
        assert home.styles.padding.top == 1


@pytest.mark.asyncio
async def test_launcher_benchmark_action_routes_without_exiting() -> None:
    """The launcher should push the benchmark screen without closing the TUI."""
    app = LauncherApp()

    async with app.run_test() as pilot:
        await pilot.pause(0.1)
        home = cast(Any, app.screen)
        with (
            patch.object(app, "open_route", new=AsyncMock()) as open_route,
            patch.object(app, "exit") as exit_mock,
        ):
            await home.action_open_benchmark()

    open_route.assert_awaited_once_with("benchmark")
    exit_mock.assert_not_called()


@pytest.mark.asyncio
async def test_launcher_config_action_routes_without_exiting() -> None:
    """The launcher should push the config screen without closing the TUI."""
    app = LauncherApp()

    async with app.run_test() as pilot:
        await pilot.pause(0.1)
        home = cast(Any, app.screen)
        with (
            patch.object(app, "open_route", new=AsyncMock()) as open_route,
            patch.object(app, "exit") as exit_mock,
        ):
            await home.action_open_config()

    open_route.assert_awaited_once_with("config")
    exit_mock.assert_not_called()


@pytest.mark.asyncio
async def test_launcher_report_action_routes_without_exiting() -> None:
    """The launcher should push the reports screen without closing the TUI."""
    app = LauncherApp()

    async with app.run_test() as pilot:
        await pilot.pause(0.1)
        home = cast(Any, app.screen)
        with (
            patch.object(app, "open_route", new=AsyncMock()) as open_route,
            patch.object(app, "exit") as exit_mock,
        ):
            await home.action_open_report()

    open_route.assert_awaited_once_with("report")
    exit_mock.assert_not_called()


@pytest.mark.asyncio
async def test_launcher_hosted_benchmark_shortcuts_are_active() -> None:
    """Benchmark shortcuts should still work when hosted by the launcher."""
    from textual.widgets import Input, TextArea

    fake_cfg = {
        "selected_sdk": "copilot",
        "copilot_model": "gpt-4o-mini",
        "verification_method": "hax",
    }
    app = LauncherApp()

    with patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg):
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await app.open_route("benchmark")
            await pilot.pause(0.3)
            screen = app.screen
            screen.query_one("#bench-name", Input).value = "demo"
            screen.query_one("#input-area", TextArea).text = "fn main() {}"

            await pilot.press("ctrl+n")
            await pilot.pause(0.1)

            assert screen.query_one("#bench-name", Input).value == ""
            assert screen.query_one("#input-area", TextArea).text == ""


@pytest.mark.asyncio
async def test_launcher_hosted_benchmark_run_shortcut_label_tracks_state() -> None:
    """The benchmark footer should show run or stop based on the active state."""
    fake_cfg = {
        "selected_sdk": "copilot",
        "copilot_model": "gpt-4o-mini",
        "verification_method": "hax",
    }
    app = LauncherApp()

    with patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg):
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await app.open_route("benchmark")
            await pilot.pause(0.3)

            screen = cast(Any, app.screen)

            assert screen.active_bindings["ctrl+enter"].binding.description == "Run benchmark"

            screen._set_benchmark_active(True, benchmark_name="demo")
            await pilot.pause(0.1)

            assert screen.active_bindings["ctrl+enter"].binding.description == "Stop benchmark"


@pytest.mark.asyncio
async def test_launcher_hosted_report_ctrl_enter_generates_report() -> None:
    """Reports should expose Ctrl+Enter for generation."""
    app = LauncherApp()

    with patch("src.tui.report.screen.discover_batch_dirs", return_value=[]):
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await app.open_route("report")
            await pilot.pause(0.3)

            with patch.object(app.screen, "_request_generate_report", new=AsyncMock()) as generate:
                await pilot.press("ctrl+enter")
                await pilot.pause(0.1)

    generate.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_launcher_hosted_config_enter_sends_chat_message() -> None:
    """Config should expose Enter as Send message when chat input has text."""
    from unittest.mock import MagicMock

    from textual.widgets import Input

    mock_session = AsyncMock()
    mock_session.send_and_wait.return_value = None
    mock_session.on_event = lambda _callback: None
    mock_provider = AsyncMock()
    mock_provider.start.return_value = None
    mock_provider.get_authenticated_user.return_value = "octocat"
    mock_provider.list_models.return_value = [ModelSelectionOption(id="gpt-test", name="GPT Test")]
    mock_provider.create_chat_session.return_value = mock_session
    mock_registry = MagicMock()
    mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
    mock_registry.create_provider.return_value = mock_provider
    app = LauncherApp()

    with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await app.open_route("config")
            await pilot.pause(0.5)
            chat_input = app.screen.query_one("#chat-input", Input)
            chat_input.focus()
            await pilot.press("h", "e", "l", "l", "o")
            app.screen.refresh_bindings()
            await pilot.pause(0.1)

            await pilot.press("enter")
            await pilot.pause(0.3)

    mock_session.send_and_wait.assert_awaited_once_with("hello")


@pytest.mark.asyncio
async def test_launcher_hosted_pages_return_to_home_with_shortcuts() -> None:
    """Hosted benchmark, config, and report pages should return to the main menu."""
    from unittest.mock import MagicMock

    fake_cfg = {
        "selected_sdk": "copilot",
        "copilot_model": "gpt-4o-mini",
        "verification_method": "hax",
    }
    benchmark_app = LauncherApp()
    with patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg):
        async with benchmark_app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await benchmark_app.open_route("benchmark")
            await pilot.pause(0.3)
            await pilot.press("q")
            await pilot.pause(0.1)
            assert type(benchmark_app.screen).__name__ == "HomeScreen"

    mock_provider = AsyncMock()
    mock_provider.start.side_effect = EnvironmentError("missing token")
    mock_registry = MagicMock()
    mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
    mock_registry.create_provider.return_value = mock_provider
    config_app = LauncherApp()
    with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
        async with config_app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await config_app.open_route("config")
            await pilot.pause(0.3)
            await cast(Any, config_app.screen).action_quit()
            await pilot.pause(0.1)
            assert type(config_app.screen).__name__ == "HomeScreen"

    report_app = LauncherApp()
    with patch("src.tui.report.screen.discover_batch_dirs", return_value=[]):
        async with report_app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.1)
            await report_app.open_route("report")
            await pilot.pause(0.3)
            await pilot.press("q")
            await pilot.pause(0.1)
            assert type(report_app.screen).__name__ == "HomeScreen"


def test_pick_highest_reasoning_effort_prefers_highest_supported() -> None:
    selected = _pick_highest_reasoning_effort(["low", "medium", "high"], "medium")
    assert selected == "high"


def test_pick_highest_reasoning_effort_supports_xhigh() -> None:
    selected = _pick_highest_reasoning_effort(["low", "high", "xhigh"], "high")
    assert selected == "xhigh"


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
    assert _status_label("Timeout after 40m of waiting for session.idle") == "timeout"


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
        session_error="Timeout after 40m of waiting for session.idle",
    )

    assert "status=timeout" in summary
    assert "metrics=missing" in summary
    assert "Timeout after 40m of waiting for session.idle" in summary

def test_verification_method_in_predefined_task(tmp_path: Path) -> None:
    """Verification method from task.yaml is parsed into PredefinedTask."""
    from src.benchmark.loader.predefined import PredefinedTaskLoader

    task_dir = tmp_path / "demo" / "task_slug"
    task_dir.mkdir(parents=True)
    (task_dir / "task.yaml").write_text(
        "task_id: example_task\n"
        "name: Example Task\n"
        "input_type: rust_code\n"
        "verification_method: hax\n",
        encoding="utf-8",
    )
    loader = PredefinedTaskLoader(tasks_root=tmp_path)
    task = loader._parse_task_yaml(task_dir / "task.yaml", "demo", "task_slug")

    assert task.verification_method == "hax"


def test_parse_args_accepts_benchmark_verification_override() -> None:
    args = parse_args(
        [
            "benchmark",
            "run",
            "--task",
            "addition",
            "--model",
            "gpt-5.3-codex",
            "--verification-method",
            "hax",
        ]
    )

    assert args.verification_method == "hax"


def test_parse_model_specs_supports_per_model_reasoning() -> None:
    specs = _parse_model_specs(
        model=None,
        models="gpt-5.3-codex:xhigh,gpt-5.2-codex:high",
    )

    assert [(spec.model_id, spec.reasoning_effort) for spec in specs] == [
        ("gpt-5.3-codex", "xhigh"),
        ("gpt-5.2-codex", "high"),
    ]


def test_parse_model_specs_accepts_comma_separated_model_flag() -> None:
    specs = _parse_model_specs(
        model="gpt-5.3-codex,gpt-5.2-codex",
        models=None,
    )

    assert [spec.model_id for spec in specs] == ["gpt-5.3-codex", "gpt-5.2-codex"]


def test_resolve_reasoning_effort_skips_reasoning_when_model_support_is_unknown() -> None:
    selected = _resolve_reasoning_effort(
        model_id="gpt-4.1",
        requested_reasoning=None,
        supported_efforts=[],
        default_effort=None,
    )

    assert selected is None


def test_resolve_reasoning_effort_validates_explicit_override() -> None:
    import pytest

    with pytest.raises(ValueError, match="does not support reasoning effort 'xhigh'"):
        _resolve_reasoning_effort(
            model_id="gpt-5.2-codex",
            requested_reasoning="xhigh",
            supported_efforts=["low", "medium", "high"],
            default_effort="high",
        )


def test_benchmark_batch_dir_groups_runs_by_verification_method(tmp_path: Path) -> None:
    batch_dir = _benchmark_batch_dir(
        tmp_path,
        task_id="addition",
        verification_method="hax",
        model="gpt-5.3-codex",
    )

    assert batch_dir == tmp_path / "hax" / "addition" / "gpt-5.3-codex"


def test_benchmark_batch_dir_disambiguates_explicit_reasoning_override(tmp_path: Path) -> None:
    batch_dir = _benchmark_batch_dir(
        tmp_path,
        task_id="addition",
        verification_method="hax",
        model="gpt-5.3-codex",
        reasoning_effort="xhigh",
        disambiguate_reasoning=True,
    )

    assert batch_dir == tmp_path / "hax" / "addition" / "gpt-5.3-codex__xhigh"


def test_user_prompt_for_task_respects_verification_override(tmp_path: Path) -> None:
    ws = tmp_path / "run_001"
    ws.mkdir(parents=True)
    (ws / "src").mkdir()
    (ws / "input.rs").write_text("pub fn add(x: u8, y: u8) -> u8 { x + y }\n", encoding="utf-8")
    task = PredefinedTask(
        task_id="addition",
        name="Addition",
        input_type="rust_code",
        task_dir=tmp_path,
        category="demo",
        slug="addition",
        verification_method="aeneas",
    )

    system_prompt, user_prompt = _user_prompt_for_task(
        ws,
        task,
        verification_method="hax",
    )

    assert system_prompt == RUST_CODE_PROMPT_HAX.format(max_retries=3)
    assert user_prompt == "The Rust code has been written to src/lib.rs. Begin the pipeline."


def test_write_benchmark_log_text_mirrors_to_logger(tmp_path: Path) -> None:
    log_path = tmp_path / "benchmark.log"
    fake_logger = FakeLogger()

    with log_path.open("w", encoding="utf-8") as log_f:
        _write_benchmark_log_text(
            log_f,
            "tool output line\n",
            cast(logging.Logger, fake_logger),
        )

    assert log_path.read_text(encoding="utf-8") == "tool output line\n"
    assert fake_logger.logged == ["tool output line"]


def test_write_benchmark_log_text_skips_empty_live_lines(tmp_path: Path) -> None:
    log_path = tmp_path / "benchmark.log"
    fake_logger = FakeLogger()

    with log_path.open("w", encoding="utf-8") as log_f:
        _write_benchmark_log_text(log_f, "\n", cast(logging.Logger, fake_logger))

    assert log_path.read_text(encoding="utf-8") == "\n"
    assert fake_logger.logged == []


def test_write_benchmark_log_text_without_live_logger(tmp_path: Path) -> None:
    log_path = tmp_path / "benchmark.log"

    with log_path.open("w", encoding="utf-8") as log_f:
        _write_benchmark_log_text(log_f, "session output line\n", None)

    assert log_path.read_text(encoding="utf-8") == "session output line\n"
