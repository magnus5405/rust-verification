from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from textual.widgets import Static

from src.tui.benchmark.screen import BenchmarkApp

""""""
@pytest.mark.asyncio
async def test_benchmark_status_shows_selected_reasoning_effort() -> None:
    fake_cfg = {
        "selected_sdk": "copilot",
        "verification_method": "hax",
        "copilot_model": "chatgpt-5.3-codex",
        "sdks": {
            "copilot": {
                "model": "chatgpt-5.3-codex",
                "reasoning_effort": "xhigh",
            }
        },
    }
    env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            status = app.query_one("#status-bar", Static)
            rendered = str(status.render())

    assert "reasoning=xhigh" in rendered


@pytest.mark.asyncio
async def test_benchmark_status_omits_reasoning_when_not_selected() -> None:
    fake_cfg = {
        "selected_sdk": "copilot",
        "verification_method": "hax",
        "copilot_model": "gpt-4.1",
        "sdks": {"copilot": {"model": "gpt-4.1", "reasoning_effort": ""}},
    }
    env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            status = app.query_one("#status-bar", Static)
            rendered = str(status.render())

    assert "reasoning=" not in rendered


@pytest.mark.asyncio
async def test_benchmark_status_shows_run_metadata() -> None:
    fake_cfg = {
        "selected_sdk": "copilot",
        "verification_method": "hax",
        "copilot_model": "gpt-4.1",
        "sdks": {"copilot": {"model": "gpt-4.1", "reasoning_effort": ""}},
    }
    fake_preferences = SimpleNamespace(
        benchmark_type="predefined_task",
        predefined_task_id="add",
        turn_type="sequential",
        max_retries=1,
    )
    env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg),
        patch("src.tui.benchmark.screen.load_user_preferences", return_value=fake_preferences),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            status = app.query_one("#status-bar", Static)
            rendered = str(status.render())

    assert "Verification Mode:" in rendered
    assert "Hax" in rendered
    assert "Task:" in rendered
    assert "add" in rendered
    assert "Continuous/Sequential:" in rendered
    assert "Sequential" in rendered
""""""
