"""Tests for top-level CLI argument parsing."""
# mypy: disable-error-code="arg-type,attr-defined"

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import src.main as main_module
from src.main import parse_args


def test_benchmark_run_max_retries_default() -> None:
    args = parse_args(["benchmark", "run", "--task", "prime"])

    assert args.max_retries == 3


def test_benchmark_run_max_retries_option_aliases() -> None:
    long_args = parse_args(
        ["benchmark", "run", "--task", "prime", "--max-retries", "4"]
    )
    short_args = parse_args(["benchmark", "run", "--task", "prime", "--retries", "2"])

    assert long_args.max_retries == 4
    assert short_args.max_retries == 2


def test_cli_benchmark_name_error_uses_leading_digit_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(
        main_module.logger,
        "error",
        lambda message, *args: errors.append(message % args if args else message),
    )

    assert main_module._log_benchmark_name_error("1233123") is True
    assert errors == ["Benchmark name cannot start with a number."]


@pytest.mark.asyncio
async def test_benchmark_run_reports_invalid_cli_benchmark_name(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class _TaskLoader:
        def resolve(self, _task_id: str) -> SimpleNamespace:
            return SimpleNamespace(
                task_id="prime",
                name="Prime",
                input_type="rust_code",
                verification_method="aeneas",
            )

    class _BadRunIndex:
        def __add__(self, _other: int) -> "_BadRunIndex":
            return self

        def __format__(self, _format_spec: str) -> str:
            return "bad.name"

    errors: list[str] = []
    monkeypatch.setattr(main_module, "PredefinedTaskLoader", _TaskLoader)
    monkeypatch.setattr(main_module, "_next_run_index", lambda _batch_dir: _BadRunIndex())
    monkeypatch.setattr(
        main_module.SettingsManager,
        "resolve_profile_model_config",
        lambda _profile_id: SimpleNamespace(
            main_model=SimpleNamespace(model_name="test-model", reasoning_effort=None)
        ),
    )
    monkeypatch.setattr(
        main_module.logger,
        "error",
        lambda message, *args: errors.append(message % args if args else message),
    )

    result = await main_module._benchmark_run_async(
        SimpleNamespace(
            task="prime",
            profile="default",
            verification_method=None,
            repeat=1,
            max_retries=3,
            sequential=False,
            output=tmp_path,
            override_directory=None,
        )
    )

    assert result == 1
    assert errors == [
        "Benchmark name can only contain letters, numbers, hyphens, or underscores."
    ]
    assert not (tmp_path / "aeneas").exists()
