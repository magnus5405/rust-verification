from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from textual.widgets import Static

from src.benchmark.orchestration.benchmark_session import BenchmarkStreamHandler
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import SDKSessionEventType
from src.tui.benchmark.screen import BenchmarkApp


def _fake_config() -> dict[str, object]:
    return {
        "selected_sdk": "copilot",
        "verification_method": "aeneas",
        "copilot_model": "gpt-4.1",
        "sdks": {"copilot": {"model": "gpt-4.1", "reasoning_effort": ""}},
    }


@pytest.mark.asyncio
async def test_benchmark_progress_header_tracks_pipeline_stage(tmp_path: Path) -> None:
    env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=_fake_config()),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            app._set_benchmark_active(True, benchmark_name="progress-test")
            pipeline = Pipeline.load("rust_code_aeneas", workspace_root=Path(tmp_path))
            app._pipeline = pipeline

            app.session_controller._set_progress_completed_steps()
            await pilot.pause(0.2)

            progress_meta = app.query_one("#progress-meta", Static)
            assert "Stage 1/7" in str(progress_meta.render())

            pipeline.record("read_file", 0, "pub fn f() {}", "", duration_seconds=0.1)
            app.session_controller._set_progress_completed_steps()
            await pilot.pause(0.2)

            assert "Stage 2/7" in str(progress_meta.render())


@pytest.mark.asyncio
async def test_benchmark_progress_header_updates_from_stream_event(tmp_path: Path) -> None:
    env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=_fake_config()),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            app._set_benchmark_active(True, benchmark_name="progress-stream-test")
            pipeline = Pipeline.load("rust_code_aeneas", workspace_root=Path(tmp_path))
            app.session_controller.on_pipeline_initialized(pipeline)
            await pilot.pause(0.2)

            progress_meta = app.query_one("#progress-meta", Static)
            assert "Stage 1/7" in str(progress_meta.render())

            handler = BenchmarkStreamHandler(
                bridge=app.session_controller,
                step_mode="rust_code_aeneas",
                bench_log=lambda _line: None,
                pipeline_state=pipeline,
            )
            pipeline.record("read_file", 0, "pub fn f() {}", "", duration_seconds=0.1)
            handler(
                SimpleNamespace(
                    type=SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
                    data=SimpleNamespace(
                        tool_call_id="call_1",
                        tool_name="read_file",
                        result=SimpleNamespace(content="pub fn f() {}"),
                    ),
                )
            )
            await pilot.pause(0.2)

            assert "Stage 2/7" in str(progress_meta.render())
