"""
Tests for the benchmark TUI.
"""

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Callable, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from types import SimpleNamespace

from src.tui.benchmark.screen import BenchmarkApp
from src.tui.benchmark.session_controller import BenchmarkSessionController
from src.models.model_interface import SDKSession, SDKSessionEventType
from src.tui.benchmark.services.benchmark_runner import run_followup


class DummyPipeline:
    def set_logger(self, _logger: Callable[[str], None]) -> None:
        return None

    def get_step_descriptions(self) -> list[str]:
        return ["Generate proof", "Run lake build"]

    def get_total_steps(self) -> int:
        return 2

    def get_current_step_index(self) -> int:
        return 1


class TestBenchmarkAppTui:
    """Widget-state tests for the benchmark runner TUI."""

    @pytest.fixture(autouse=True)
    def _stub_benchmark_boot_config(self) -> Iterator[None]:
        """CI runners and ``patch.dict(..., clear=True)`` have no saved copilot model file."""
        fake_cfg = {
            "selected_sdk": "copilot",
            "copilot_model": "gpt-4o-mini",
            "verification_method": "hax",
        }
        with patch("src.tui.benchmark.screen.load_flat_runtime_config", return_value=fake_cfg):
            yield

    @pytest.mark.asyncio
    async def test_run_button_stays_enabled_when_idle(self) -> None:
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
    async def test_mode_row_does_not_expand_to_terminal_height(self) -> None:
        """Mode selector row should keep natural height and sit directly above config controls."""
        from textual.containers import Horizontal

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause(0.2)
                mode_row = app.query_one("#mode-row", Horizontal)
                config_row = app.query_one("#config-row", Horizontal)

                assert mode_row.region.height <= 6
                assert config_row.region.y == mode_row.region.y + mode_row.region.height

    @pytest.mark.asyncio
    async def test_keyboard_run_with_empty_name_shows_warning(self) -> None:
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
    async def test_keyboard_run_stops_active_benchmark(self) -> None:
        """Ctrl+Enter should follow the active End button state."""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._set_benchmark_active(True, benchmark_name="increment-3")

                with (
                    patch.object(app, "_request_benchmark_end") as end_mock,
                    patch.object(app, "_request_followup_send") as followup_mock,
                    patch.object(app, "_request_benchmark_start") as start_mock,
                ):
                    app.action_run_benchmark()

                end_mock.assert_called_once_with()
                followup_mock.assert_not_called()
                start_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_keyboard_new_benchmark_is_blocked_while_active(self) -> None:
        """Ctrl+N should not end or replace an active benchmark session."""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._set_benchmark_active(True, benchmark_name="increment-3")

                with (
                    patch.object(app, "notify") as notify_mock,
                    patch.object(app, "_request_benchmark_end") as end_mock,
                ):
                    app.action_new_benchmark()

                notify_mock.assert_called_once_with(
                    "End the current benchmark before starting another one.",
                    severity="warning",
                )
                end_mock.assert_not_called()
                assert app.state.benchmark_active

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_end_button_running_title_and_followup(self) -> None:
        """Active benchmarks should swap setup controls for end/follow-up controls."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Input, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, object())
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                run_button = app.query_one("#run-btn", Button)
                running_title = app.query_one("#running-title", Static)
                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)
                idle_panel = app.query_one("#idle-panel", Horizontal)

                assert str(run_button.label) == "■ End"
                assert run_button.variant == "error"
                assert "increment-3" in str(running_title.render())
                assert followup_row.display
                assert not followup_input.disabled
                assert not idle_panel.display

    @pytest.mark.asyncio
    async def test_session_usage_info_updates_running_context_label(self) -> None:
        """Running benchmarks should show session context usage beside the progress bar."""
        from textual.widgets import Static

        class StagePipeline:
            def get_total_steps(self) -> int:
                return 4

            def get_current_step_index(self) -> int:
                return 1

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                context_usage = app.query_one("#context-usage", Static)
                assert context_usage.display
                assert "Context: -- / --" in str(context_usage.render())

                progress_meta = app.query_one("#progress-meta", Static)
                assert progress_meta.display
                assert "0% ⋅ Stage 0/0" in str(progress_meta.render())

                app._pipeline = StagePipeline()
                app.session_controller._set_progress_completed_steps()
                assert "25% ⋅ Stage 1/4" in str(progress_meta.render())

                app.session_controller.on_stream_event(
                    SimpleNamespace(
                        type=SDKSessionEventType.SESSION_USAGE_INFO,
                        data=SimpleNamespace(
                            tokenLimit=256000,
                            currentTokens=200000,
                            messagesLength=12,
                        ),
                    )
                )

                assert "Context: 200K / 256K" in str(context_usage.render())
                assert app.state.session_context_messages_length == 12

    @pytest.mark.asyncio
    async def test_active_busy_benchmark_keeps_followup_visible_but_disabled(self) -> None:
        """The follow-up row should stay visible during active runs, but disabled while busy."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, object())
                app.state.busy = True
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert followup_row.display
                assert followup_input.disabled

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_followup_even_without_session(self) -> None:
        """The follow-up controls should stay visible even if no session is currently available."""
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
                assert followup_input.disabled

    @pytest.mark.asyncio
    async def test_ending_benchmark_restores_setup_controls(self) -> None:
        """Ending a benchmark should return the app to setup mode."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, object())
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
    async def test_request_benchmark_end_aborts_active_session_before_worker_cancel(self) -> None:
        """Stopping an in-flight benchmark should abort the live agent session."""

        class StubModelManager:
            def __init__(self) -> None:
                self.stop_calls = 0

            def get_active_session(self) -> SDKSession | None:
                return cast(SDKSession, object())

            async def stop_session(self) -> None:
                self.stop_calls += 1

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                stub_manager = StubModelManager()
                app._modelManager = stub_manager  # type: ignore[assignment]
                app.state.busy = True
                app._set_benchmark_active(True, benchmark_name="increment-3")

                with patch.object(app.workers, "cancel_group") as cancel_group:
                    app._request_benchmark_end()

                for _ in range(100):
                    await pilot.pause(0.01)
                    if stub_manager.stop_calls == 1:
                        break

                assert stub_manager.stop_calls == 1
                assert (app, "benchmark") in [call.args for call in cancel_group.call_args_list]

    @pytest.mark.asyncio
    async def test_action_quit_stops_active_benchmark_before_exit(self) -> None:
        """Quitting should stop the live benchmark session even when one is active."""

        class StubModelManager:
            def __init__(self) -> None:
                self.stop_calls = 0

            def get_active_session(self) -> SDKSession | None:
                return cast(SDKSession, object())

            async def stop_session(self) -> None:
                self.stop_calls += 1

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                stub_manager = StubModelManager()
                app._modelManager = stub_manager  # type: ignore[assignment]
                app.state.busy = True
                app._set_benchmark_active(True, benchmark_name="increment-3")

                with (
                    patch.object(app.workers, "cancel_group") as cancel_group,
                    patch("src.tui.benchmark.screen.close_or_return_home", new=AsyncMock()) as close_mock,
                ):
                    await app.action_quit()

                assert stub_manager.stop_calls == 1
                assert (app, "benchmark") in [call.args for call in cancel_group.call_args_list]
                close_mock.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_run_session_turn_keeps_followup_visible_after_completion(self) -> None:
        """A completed agent turn should not crash and should expose follow-up input."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        class DummySession:
            _handlers: list[Callable[[SimpleNamespace], None]]

            def __init__(self) -> None:
                self._handlers = []

            async def send(self, _payload: object) -> str:
                event = SimpleNamespace(
                    type=SDKSessionEventType.SESSION_IDLE,
                    data=SimpleNamespace(background_tasks=None),
                )
                for handler in list(self._handlers):
                    handler(event)
                return "mid"

            async def send_and_wait(self, _payload: object, timeout: float | None = None) -> None:
                del timeout
                return None

            def on(
                self,
                _handler: Callable[[SimpleNamespace], None],
            ) -> Callable[[], None]:
                self._handlers.append(_handler)

                def _unsub() -> None:
                    self._handlers.remove(_handler)

                return _unsub

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, DummySession())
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

    @pytest.mark.asyncio
    async def test_auto_retry_session_keeps_going_until_lake_succeeds(self) -> None:
        """Automatic benchmark runs should continue with the recovery prompt after a failed turn."""

        app_stub = cast(
            BenchmarkApp,
            SimpleNamespace(
                state=SimpleNamespace(
                    last_turn_session_error=None,
                    benchmark_turns_completed=0,
                    bench_log_file=None,
                )
            ),
        )
        controller = BenchmarkSessionController(app_stub)
        controller.run_session_turn = AsyncMock()  # type: ignore[method-assign]
        controller.persist_benchmark_result = AsyncMock()  # type: ignore[method-assign]
        controller._latest_lake_build_success = MagicMock(  # type: ignore[method-assign]
            side_effect=[False, True]
        )
        controller.handle_post_turn_completion = AsyncMock()  # type: ignore[method-assign]
        controller.bench_log = MagicMock()  # type: ignore[method-assign]

        workspace = Path("/workspaces/rust-verification/benchmarks/increment-5")
        container = SimpleNamespace(is_attached=False)

        await controller._run_benchmark_turns(
            workspace=workspace,
            benchmark_pipeline=object(),
            container=container,
            user_prompt="start benchmark",
        )

        assert controller.run_session_turn.await_count == 2
        first_prompt = controller.run_session_turn.await_args_list[0].args[0]
        second_prompt = controller.run_session_turn.await_args_list[1].args[0]
        assert first_prompt == "start benchmark"
        assert "Previous turn ended with lake_build failure" in second_prompt
        assert controller.persist_benchmark_result.await_count == 2
        controller.handle_post_turn_completion.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_streaming_message_deltas_are_coalesced_before_render(self) -> None:
        """Streaming should keep only one pending UI update for the assistant widget."""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._container = app.query_one("#output-container")
                app.session_controller.UI_UPDATE_INTERVAL_SECONDS = 60.0
                app.session_controller.on_stream_event(
                    SimpleNamespace(
                        type=SDKSessionEventType.ASSISTANT_TURN_START,
                        data=SimpleNamespace(),
                    )
                )
                app.session_controller.on_stream_event(
                    SimpleNamespace(
                        type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
                        data=SimpleNamespace(delta_content="hello"),
                    )
                )

                for _ in range(100):
                    app.session_controller.on_stream_event(
                        SimpleNamespace(
                            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
                            data=SimpleNamespace(delta_content="!"),
                        )
                    )

                assert len(app.session_controller._pending_widget_updates) == 1
                assert app.session_controller._ui_flush_scheduled
                app.session_controller.flush_pending_ui_updates()
                assert app.session_controller._pending_widget_updates == {}
                assert "".join(app.state.response_buffer) == "hello" + ("!" * 100)

    def test_stream_event_permission_denial_suppresses_write_success(self) -> None:
        """Denied writes should render as permission failures, not successful writes."""
        app_stub = cast(
            BenchmarkApp,
            SimpleNamespace(
                state=SimpleNamespace(
                    bench_log_file=None,
                    live_output_lines=[],
                    live_output_widget=None,
                )
            ),
        )
        controller = BenchmarkSessionController(app_stub)
        controller.mount_output = MagicMock()  # type: ignore[method-assign]
        controller._set_progress_completed_steps = MagicMock()  # type: ignore[method-assign]

        controller.on_stream_event(
            SimpleNamespace(
                type=SDKSessionEventType.TOOL_EXECUTION_START,
                data=SimpleNamespace(
                    tool_name="write_file",
                    tool_call_id="call_1",
                    arguments={"path": "src/lib.rs", "content": "pub fn f() {}\n"},
                ),
            )
        )
        controller.on_stream_event(
            SimpleNamespace(
                type=SDKSessionEventType.PERMISSION_REQUESTED,
                data=SimpleNamespace(
                    request_id="perm_1",
                    permission_request=SimpleNamespace(
                        tool_call_id="call_1",
                        tool_name="write_file",
                        kind="custom-tool",
                    ),
                ),
            )
        )
        controller.on_stream_event(
            SimpleNamespace(
                type=SDKSessionEventType.PERMISSION_COMPLETED,
                data=SimpleNamespace(
                    request_id="perm_1",
                    result=SimpleNamespace(
                        kind="denied-by-rules",
                        feedback="Denied write to 'src/lib.rs' during stage 'aeneas_proof'.",
                        message="Requested write target is not allowed in the current stage.",
                        rules=["Writes are restricted by pipeline stage: aeneas_proof"],
                        path="/",
                    ),
                ),
            )
        )
        controller.on_stream_event(
            SimpleNamespace(
                type=SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
                data=SimpleNamespace(tool_call_id="call_1", tool_name=None, result=None),
            )
        )

        rendered = "\n".join(call.args[0] for call in controller.mount_output.call_args_list)
        assert "write_file request denied by permission handler" in rendered
        assert "Denied write to 'src/lib.rs'" in rendered
        assert "[green]✔" not in rendered
        assert "pub fn f()" not in rendered

    @pytest.mark.asyncio
    async def test_completed_benchmark_keeps_followup_visible_with_local_session_fallback(self) -> None:
        """Finishing a run should keep the benchmark active when a local session handle exists."""
        from textual.containers import Horizontal
        from textual.widgets import Input, TextArea

        async def fake_run_benchmark(
            app: BenchmarkApp,
            *,
            name: str,
            container: object,
            text: str = "",
            predefined_task_id: str | None = None,
        ) -> None:
            del name, container, text, predefined_task_id
            app._session = cast(SDKSession, object())

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app.query_one("#bench-name", Input).value = "increment-6"
                app.query_one("#input-area", TextArea).text = "fn add(a: u32, b: u32) -> u32 { a + b }"

                with (
                    patch("src.tui.benchmark.screen.run_benchmark", side_effect=fake_run_benchmark),
                    patch.object(app._modelManager, "get_active_session", return_value=None),
                ):
                    app._start_benchmark()
                    for _ in range(200):
                        await pilot.pause(0.01)
                        if not app.state.busy:
                            break

                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert app.state.benchmark_active
                assert followup_row.display
                assert not followup_input.disabled

    @pytest.mark.asyncio
    async def test_followup_send_accepts_local_session_fallback(self) -> None:
        """Follow-up send should work when only the local benchmark session handle is available."""
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, object())
                app._set_benchmark_active(True, benchmark_name="increment-7")
                app.query_one("#followup-input", Input).value = "Why is the proof accepted?"

                with (
                    patch.object(app._modelManager, "get_active_session", return_value=None),
                    patch.object(app, "_send_followup") as send_followup,
                    patch.object(app, "notify") as notify_mock,
                ):
                    app._request_followup_send()

                send_followup.assert_called_once_with("Why is the proof accepted?")
                notify_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_run_session_leaves_followup_input_empty_after_failed_turn(
        self,
        tmp_path: Path,
    ) -> None:
        """A failed turn should return control to the TUI with a simple empty follow-up box."""
        from textual.widgets import Input

        ws = tmp_path / "increment-8"
        (ws / "results").mkdir(parents=True)
        (ws / "results" / "metrics.json").write_text(
            '{"lean": {"lean_build_success": false}}',
            encoding="utf-8",
        )
        (ws / "results" / "pipeline_stages.json").write_text(
            '{"stages":[{"stage":"lake_build","exit_code":1,"stderr":"error: blocked proof"}]}',
            encoding="utf-8",
        )

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)

                with (
                    patch("src.tui.benchmark.session_controller.create_benchmark_tools", return_value=([], DummyPipeline())),
                    patch.object(app._modelManager, "set_pipeline"),
                    patch.object(app._modelManager, "get_permission_handler", return_value=object()),
                    patch.object(app._modelManager, "create_session", new=AsyncMock()),
                    patch.object(app._modelManager, "get_active_session", return_value=object()),
                    patch.object(app._modelManager, "add_session_callback", return_value=lambda: None),
                    patch.object(app.session_controller, "run_session_turn", new=AsyncMock()) as run_turn,
                    patch.object(app.session_controller, "persist_benchmark_result", new=AsyncMock()),
                ):
                    container = app.query_one("#output-container")
                    await app.session_controller.run_session(
                        workspace=ws,
                        system_prompt="system",
                        user_prompt="begin",
                        mode="rust_code",
                        verification_method="hax",
                        container=container,
                    )

                await pilot.pause(0.2)

                followup_input = app.query_one("#followup-input", Input)
                assert run_turn.await_count == 3
                assert app.state.benchmark_turns_completed == 3
                assert followup_input.value == ""

    @pytest.mark.asyncio
    async def test_run_followup_leaves_input_empty_after_failed_turn(
        self,
        tmp_path: Path,
    ) -> None:
        """A failed follow-up turn should leave the textbox empty for manual retry text."""
        from textual.widgets import Input

        ws = tmp_path / "increment-9"
        (ws / "results").mkdir(parents=True)
        (ws / "results" / "metrics.json").write_text(
            '{"lean": {"lean_build_success": false}}',
            encoding="utf-8",
        )
        (ws / "results" / "pipeline_stages.json").write_text(
            '{"stages":[{"stage":"lake_build","exit_code":1,"stderr":"error: still blocked"}]}',
            encoding="utf-8",
        )

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app.state.active_workspace = ws
                app.state.benchmark_turns_completed = 1
                app._pipeline = MagicMock()
                app._session = cast(SDKSession, object())
                app._set_benchmark_active(True, benchmark_name="increment-9")

                with (
                    patch.object(app.session_controller, "run_session_turn", new=AsyncMock()),
                    patch.object(app.session_controller, "persist_benchmark_result", new=AsyncMock()),
                ):
                    container = app.query_one("#output-container")
                    await run_followup(app, prompt="try again", container=container)

                await pilot.pause(0.2)

                followup_input = app.query_one("#followup-input", Input)
                assert app.state.benchmark_turns_completed == 2
                assert followup_input.value == ""
                assert not followup_input.disabled

    @pytest.mark.asyncio
    async def test_run_session_aeneas_runs_lake_build_before_creating_session(
        self,
        tmp_path: Path,
    ) -> None:
        """Aeneas sessions should initialize and build Lean project before session creation."""

        ws = tmp_path / "increment-aeneas"
        ws.mkdir(parents=True)
        (ws / "proofs").mkdir(parents=True)

        call_order: list[str] = []

        async def _aeneas_init(
            _workspace: Path,
            _on_output: Callable[[str], None],
        ) -> dict[str, object]:
            call_order.append("aeneas_init")
            return {"ok": True}

        async def _run_cmd(*_args: Any, **_kwargs: Any) -> dict[str, object]:
            call_order.append("lake_build")
            return {"exit_code": 0, "stdout": "", "stderr": ""}

        async def _create_session(_session_cfg: object) -> None:
            call_order.append("create_session")

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)

                with (
                    patch(
                        "src.tui.benchmark.session_controller.create_benchmark_tools",
                        return_value=([], DummyPipeline()),
                    ),
                    patch.object(app._modelManager, "set_pipeline"),
                    patch.object(app._modelManager, "get_permission_handler", return_value=object()),
                    patch.object(app._modelManager, "create_session", side_effect=_create_session),
                    patch.object(app._modelManager, "get_active_session", return_value=object()),
                    patch.object(app._modelManager, "add_session_callback", return_value=lambda: None),
                    patch.object(app.session_controller, "run_session_turn", new=AsyncMock()),
                    patch.object(app.session_controller, "persist_benchmark_result", new=AsyncMock()),
                    patch("src.tui.benchmark.session_controller.aeneas_init", side_effect=_aeneas_init),
                    patch("src.tui.benchmark.session_controller.run_cmd", side_effect=_run_cmd) as run_cmd_mock,
                ):
                    container = app.query_one("#output-container")
                    await app.session_controller.run_session(
                        workspace=ws,
                        system_prompt="system",
                        user_prompt="begin",
                        mode="rust_code",
                        verification_method="aeneas",
                        container=container,
                    )

        assert call_order == ["aeneas_init", "lake_build", "create_session"]
        run_cmd_mock.assert_awaited_once_with(
            "lake",
            "build",
            cwd=ws / "proofs",
            on_output=app.session_controller.on_tool_output,
            timeout=600,
        )

    @pytest.mark.asyncio
    async def test_run_session_aeneas_stops_when_initial_lake_build_fails(
        self,
        tmp_path: Path,
    ) -> None:
        """A failed initial Aeneas lake build should stop before creating a session."""

        ws = tmp_path / "increment-aeneas-fail"
        ws.mkdir(parents=True)
        (ws / "proofs").mkdir(parents=True)

        async def _run_cmd(*_args: Any, **kwargs: Any) -> dict[str, object]:
            kwargs["on_output"]("lake build console line")
            return {
                "exit_code": 1,
                "stdout": "lake stdout details",
                "stderr": "lake stderr details",
            }

        rendered = ""
        log_text = ""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)

                with (
                    patch(
                        "src.tui.benchmark.session_controller.create_benchmark_tools",
                        return_value=([], DummyPipeline()),
                    ),
                    patch.object(app._modelManager, "set_pipeline"),
                    patch.object(app._modelManager, "get_permission_handler", return_value=object()),
                    patch.object(app._modelManager, "create_session", new=AsyncMock()) as create_session_mock,
                    patch.object(app._modelManager, "get_active_session", return_value=object()),
                    patch.object(app._modelManager, "add_session_callback", return_value=lambda: None),
                    patch.object(app.session_controller, "run_session_turn", new=AsyncMock()) as run_turn_mock,
                    patch.object(app.session_controller, "persist_benchmark_result", new=AsyncMock()),
                    patch(
                        "src.tui.benchmark.session_controller.aeneas_init",
                        new=AsyncMock(return_value={"ok": True}),
                    ),
                    patch("src.tui.benchmark.session_controller.run_cmd", side_effect=_run_cmd),
                ):
                    container = app.query_one("#output-container")
                    await app.session_controller.run_session(
                        workspace=ws,
                        system_prompt="system",
                        user_prompt="begin",
                        mode="rust_code",
                        verification_method="aeneas",
                        container=container,
                    )
                    await pilot.pause(0.2)
                    rendered = "\n".join(str(child.render()) for child in container.children)
                    log_text = (ws / "benchmark.log").read_text(encoding="utf-8")

        create_session_mock.assert_not_awaited()
        run_turn_mock.assert_not_awaited()
        assert "lake build console line" in rendered
        assert "lake stdout details" in rendered
        assert "lake stderr details" in rendered
        assert "lake build console line" in log_text
        assert "lake stdout details" in log_text
        assert "lake stderr details" in log_text

    @pytest.mark.asyncio
    async def test_startup_failure_keeps_benchmark_output_visible(
        self,
        tmp_path: Path,
    ) -> None:
        """A startup failure should not erase the console output it just displayed."""
        from textual.widgets import Input, Static, TextArea

        name = f"lake-fail-ui-{tmp_path.name}"

        async def fake_run_benchmark(
            app: BenchmarkApp,
            *,
            name: str,
            container: object,
            text: str = "",
            predefined_task_id: str | None = None,
        ) -> None:
            del name, text, predefined_task_id
            container_view: Any
            container_view = container
            await container_view.mount(Static("lake build console line", id="lake-failure-output"))
            app.state.last_turn_session_error = "Initial 'lake build' failed"
            app._session = None

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app.query_one("#bench-name", Input).value = name
                app.query_one("#input-area", TextArea).text = "fn add(a: i32, b: i32) -> i32 { a + b }"

                with (
                    patch("src.tui.benchmark.screen.run_benchmark", side_effect=fake_run_benchmark),
                    patch.object(app._modelManager, "get_active_session", return_value=None),
                ):
                    app._start_benchmark()
                    for _ in range(200):
                        await pilot.pause(0.01)
                        if not app.state.busy:
                            break
                    await pilot.pause(0.2)

                output_container = app.query_one("#output-container")
                rendered = "\n".join(str(child.render()) for child in output_container.children)
                assert not app.state.benchmark_active
                assert "lake build console line" in rendered

    @pytest.mark.asyncio
    async def test_followup_send_collapses_newlines_to_single_line(self) -> None:
        """Submitted follow-up text should be normalized to a simple single line."""
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = cast(SDKSession, object())
                app._set_benchmark_active(True, benchmark_name="increment-11")
                app.query_one("#followup-input", Input).value = "Please retry\nwith one more pass"

                with (
                    patch.object(app._modelManager, "get_active_session", return_value=None),
                    patch.object(app, "_send_followup") as send_followup,
                ):
                    app._request_followup_send()

                send_followup.assert_called_once_with("Please retry with one more pass")

    @pytest.mark.asyncio
    async def test_followup_controls_reveal_while_background_metrics_persist(
        self,
        tmp_path: Path,
    ) -> None:
        """The TUI should stop being busy before slow background metrics persistence finishes."""
        from textual.containers import Horizontal
        from textual.widgets import Input, TextArea

        class DummyPipeline:
            log: Callable[[str], None]
            
            def __init__(self) -> None:
                self.log = lambda msg: print(msg)

            def summary(self) -> dict[str, object]:
                return {"lake_passed": False, "stages": []}

        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_metrics_persist(**_kwargs: Any) -> None:
            started.set()
            await release.wait()

        async def fake_run_benchmark(
            app: BenchmarkApp,
            *,
            name: str,
            container: object,
            text: str = "",
            predefined_task_id: str | None = None,
        ) -> None:
            del name, container, text, predefined_task_id
            ws = tmp_path / "increment-10"
            (ws / "results").mkdir(parents=True, exist_ok=True)
            app.state.active_workspace = ws
            app._session = cast(SDKSession, object())
            app._pipeline = DummyPipeline()
            await app.session_controller.persist_benchmark_result(ws, app._pipeline)

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app.query_one("#bench-name", Input).value = "increment-10"
                app.query_one("#input-area", TextArea).text = "fn add(a: i32, b: i32) -> i32 { a + b }"

                with (
                    patch("src.tui.benchmark.screen.run_benchmark", side_effect=fake_run_benchmark),
                    patch("src.tui.benchmark.session_controller.persist_benchmark_result", side_effect=slow_metrics_persist),
                    patch.object(app._modelManager, "get_active_session", return_value=None),
                ):
                    app._start_benchmark()
                    for _ in range(200):
                        await pilot.pause(0.01)
                        if started.is_set() and not app.state.busy:
                            break

                    followup_row = app.query_one("#followup-row", Horizontal)
                    followup_input = app.query_one("#followup-input", Input)

                    assert started.is_set()
                    assert not app.state.busy
                    assert app.state.benchmark_active
                    assert followup_row.display
                    assert not followup_input.disabled

                    release.set()
                    await pilot.pause(0.05)

    @pytest.mark.asyncio
    async def test_live_tool_output_is_rendered_in_main_output_log(self) -> None:
        """Live subprocess lines should appear in the main output transcript."""
        tool_line = "cargo test -- --nocapture"

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._container = app.query_one("#output-container")
                app.session_controller.on_tool_output(tool_line)
                await pilot.pause(0.2)
                output_container = app.query_one("#output-container")
                rendered = "\n".join(str(child.render()) for child in output_container.children)
                assert tool_line in rendered
