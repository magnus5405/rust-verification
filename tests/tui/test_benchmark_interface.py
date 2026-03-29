"""
Tests for the benchmark TUI.
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from src.benchmark.benchmark import BenchmarkApp


class TestBenchmarkAppTui:
    """Widget-state tests for the benchmark runner TUI."""

    @pytest.fixture(autouse=True)
    def _stub_benchmark_boot_config(self):
        """CI runners and ``patch.dict(..., clear=True)`` have no saved copilot model file."""
        fake_cfg = {
            "selected_sdk": "copilot",
            "copilot_model": "gpt-4o-mini",
        }
        with patch("src.tui.benchmark_interface.load_config", return_value=fake_cfg):
            yield

    @pytest.mark.asyncio
    async def test_run_button_stays_enabled_when_idle(self):
        """The run button should remain enabled when idle, even without a name."""
        from textual.widgets import Button, Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                run_button = app.query_one("#run-btn", Button)
                bench_name = app.query_one("#bench-name", Input)

                assert not run_button.disabled

                bench_name.value = "demo-benchmark"
                await pilot.pause(0.2)

                assert not run_button.disabled

    @pytest.mark.asyncio
    async def test_keyboard_run_with_empty_name_shows_warning(self):
        """Ctrl+Enter path should warn instead of trying to start a benchmark."""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                with (
                    patch.object(app, "notify") as notify_mock,
                    patch.object(app, "_start_benchmark") as start_mock,
                ):
                    app.action_run_benchmark()

                notify_mock.assert_called_once_with("Enter a benchmark name.", severity="warning")
                start_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_end_button_running_title_and_followup(self):
        """Active benchmarks should swap setup controls for end/follow-up controls."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = object()
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                run_button = app.query_one("#run-btn", Button)
                running_title = app.query_one("#running-title", Static)
                followup_row = app.query_one("#followup-row", Horizontal)
                idle_panel = app.query_one("#idle-panel", Horizontal)

                assert str(run_button.label) == "■ End"
                assert run_button.variant == "error"
                assert "increment-3" in str(running_title.render())
                assert followup_row.display
                assert not idle_panel.display

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_followup_even_without_session(self):
        """The follow-up controls should stay visible for any idle active benchmark."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = None
                app._busy = False
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert followup_row.display
                assert not followup_input.disabled

    @pytest.mark.asyncio
    async def test_ending_benchmark_restores_setup_controls(self):
        """Ending a benchmark should return the app to setup mode."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = object()
                app._set_benchmark_active(True, benchmark_name="increment-3")
                container = app.query_one("#output-container")
                await container.mount(Static("old output", id="test-output"))
                app._finalize_benchmark_end()
                # Output reset is scheduled via ``call_next``; wait until it runs.
                children_ids: list[str | None] = []
                for _ in range(200):
                    await pilot.pause(0.01)
                    children_ids = [child.id for child in container.children]
                    if children_ids == ["welcome-msg"]:
                        break

                run_button = app.query_one("#run-btn", Button)
                followup_row = app.query_one("#followup-row", Horizontal)
                idle_panel = app.query_one("#idle-panel", Horizontal)

                assert str(run_button.label) == "▶ Run"
                assert run_button.variant == "success"
                assert not followup_row.display
                assert idle_panel.display
                assert children_ids == ["welcome-msg"]

    @pytest.mark.asyncio
    async def test_run_session_turn_keeps_followup_visible_after_completion(self):
        """A completed agent turn should not crash and should expose follow-up input."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        class DummySession:
            async def send(self, _payload):
                return "mid"

            async def send_and_wait(self, _payload, timeout=None):
                return None

            def on(self, _handler):
                def _unsub():
                    return None

                return _unsub

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = DummySession()
                app._active_workspace = Path("/workspaces/rust-verification/benchmarks/increment-5")
                app._set_benchmark_active(True, benchmark_name="increment-5")

                container = app.query_one("#output-container")
                await app._run_session_turn("continue", container)
                app._busy = False
                app._update_run_button_state()
                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert followup_row.display
                assert not followup_input.disabled
