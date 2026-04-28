"""Tests for the unified launcher entry point."""

import json
import logging
from pathlib import Path
from typing import cast
from unittest.mock import patch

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
