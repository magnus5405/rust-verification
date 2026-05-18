from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from textual.widgets import Select

from src.tui.benchmark.screen import BenchmarkApp
from src.tui.settings import UserPreferences


def _fake_config() -> dict[str, object]:
    return {
        "selected_sdk": "copilot",
        "verification_method": "hax",
        "copilot_model": "gpt-4.1",
        "sdks": {"copilot": {"model": "gpt-4.1", "reasoning_effort": ""}},
    }


@pytest.mark.asyncio
async def test_cargo_crate_mode_forces_aeneas_verification() -> None:
    preferences = UserPreferences(benchmark_type="cargo_crate")
    env_without_token = {key: value for key, value in os.environ.items() if key != "GITHUB_TOKEN"}

    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=_fake_config()),
        patch("src.tui.benchmark.screen.load_user_preferences", return_value=preferences),
        patch("src.tui.benchmark.screen.update_user_preferences"),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            verification_select = app.query_one("#verification-method-select", Select)

            assert app.state.input_mode == "cargo_crate"
            assert app.state.selected_verification_method == "aeneas"
            assert verification_select.value == "aeneas"
            assert verification_select.disabled


@pytest.mark.asyncio
async def test_non_crate_modes_can_choose_verification_method() -> None:
    preferences = UserPreferences(benchmark_type="rust_code")
    env_without_token = {key: value for key, value in os.environ.items() if key != "GITHUB_TOKEN"}

    with (
        patch.dict("os.environ", env_without_token, clear=True),
        patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=_fake_config()),
        patch("src.tui.benchmark.screen.load_user_preferences", return_value=preferences),
        patch("src.tui.benchmark.screen.update_user_preferences"),
    ):
        app = BenchmarkApp()
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            verification_select = app.query_one("#verification-method-select", Select)

            assert app.state.input_mode == "rust_code"
            assert app.state.selected_verification_method == "hax"
            assert verification_select.value == "hax"
            assert not verification_select.disabled
