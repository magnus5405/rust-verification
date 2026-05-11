# mypy: disable-error-code="assignment"
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.tui.benchmark.screen import BenchmarkApp


def test_request_benchmark_start_rejects_leading_digit_name(
    monkeypatch: Any,
) -> None:
    app = BenchmarkApp()
    app.state.model_id = "test-model"
    messages: list[tuple[str, str | None]] = []

    def fail_start() -> None:
        raise AssertionError("benchmark should not start")

    def fail_get_max_retries(*_args: Any, **_kwargs: Any) -> int:
        raise AssertionError("retry validation should not run for an invalid benchmark name")

    monkeypatch.setattr(app, "_get_benchmark_name", lambda: "1233123")
    monkeypatch.setattr(app, "_get_max_retries", fail_get_max_retries)
    monkeypatch.setattr(app, "_update_run_button_state", lambda: None)
    monkeypatch.setattr(app, "_start_benchmark", fail_start)
    monkeypatch.setattr(
        app,
        "notify",
        lambda message, *args, **kwargs: messages.append((message, kwargs.get("severity"))),
    )

    app._request_benchmark_start()

    assert messages == [("Benchmark name cannot start with a number.", "error")]


def test_request_benchmark_start_still_rejects_existing_folder(
    monkeypatch: Any,
    tmp_path: Path,
) -> None:
    app = BenchmarkApp()
    app.state.model_id = "test-model"
    name = "existing-run"
    (tmp_path / name).mkdir()
    app._modelManager = SimpleNamespace(_workspace_mgr=SimpleNamespace(base_dir=tmp_path))
    retry_input = SimpleNamespace(value="")
    messages: list[tuple[str, str | None]] = []

    def fail_start() -> None:
        raise AssertionError("benchmark should not start")

    monkeypatch.setattr(app, "_get_benchmark_name", lambda: name)
    monkeypatch.setattr(app, "_get_max_retries", lambda: 3)
    monkeypatch.setattr(app, "_update_run_button_state", lambda: None)
    monkeypatch.setattr(app, "_start_benchmark", fail_start)
    monkeypatch.setattr(app, "query_one", lambda *_args, **_kwargs: retry_input)
    monkeypatch.setattr(
        app,
        "notify",
        lambda message, *args, **kwargs: messages.append((message, kwargs.get("severity"))),
    )
    monkeypatch.setattr(
        "src.tui.benchmark.screen.update_user_preferences",
        lambda **_kwargs: None,
    )

    app._request_benchmark_start()

    assert messages == [
        (
            "Benchmark 'existing-run' already exists under benchmarks/. Choose a different name.",
            "error",
        )
    ]
