# mypy: disable-error-code="assignment,no-untyped-call,no-untyped-def,var-annotated"
from __future__ import annotations
from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, PipelineType
from src.models.model_interface import ModelSelectionOption, SessionConfiguration
from src.models.model_manager import ModelManager
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


class _ContinuousTrackingClient:
    def __init__(
        self,
        model_name: str,
        models: list[ModelSelectionOption],
        session_tool_calls: list[list[str]],
    ) -> None:
        self.model_name = model_name
        self.models = models
        self.session_tool_calls: list[list[str]] = session_tool_calls
        self._session = None

        models[0] = ModelSelectionOption(
            id=model_name,
            name=model_name,
        )

    async def list_models(self):
        return self.models

    async def create_session(self, session_config: SessionConfiguration):
        # Record which tools were exposed to the continuous session
        tool_names: list[str] = [tool.name for tool in session_config.tools]
        self.session_tool_calls.append(tool_names)

        # Mock session: advances through every stage on its own by repeatedly
        # invoking advance_to_next_task, mirroring the behaviour an agent would
        # exhibit in real continuous mode.
        class _ContinuousSession:
            def __init__(self):
                self.call_count = 0

            async def send(self, payload):
                self.call_count += 1
                if self._advance_tool is not None:
                    await self._advance_tool.callable(self._advance_tool.paramtypes())

                for handler in list(self._handlers):
                    handler(
                        {
                            "type": "SESSION_IDLE",
                            "data": {"background_tasks": {"agents": [], "shells": []}},
                        }
                    )

            def on(self, handler):
                self._handlers.append(handler)
                return lambda: self._handlers.remove(handler) if handler in self._handlers else None

            @property
            def _advance_tool(self):
                for tool in session_config.tools:
                    if tool.name == "advance_to_next_task":
                        return tool
                return None

            _handlers = []

        session = _ContinuousSession()
        self._session = session
        return session

    async def stop_session(self):
        return None


class _ContinuousModelManager(ModelManager):
    def __init__(self, client):
        self._logger = lambda _x: None
        self._clients = {SDKClientKind.COPILOT_CLIENT: client}
        self._session = None
        self._active_client_id = None
        self._active_workspace = None
        self._permission_handler = None

    def get_available_clients(self):
        return list(self._clients.keys()) + [SDKClientKind.COPILOT_CLIENT]

    def get_client(self, client_id):
        return self._clients.get(client_id)

    def get_benchmark_logger(self):
        return lambda _x: None

    def set_pipeline(self, pipeline):
        pass

    def get_permission_handler(self):
        class MockHandler:
            def request(self, *args, **kwargs):
                return True
        return MockHandler()


@pytest.mark.asyncio
async def test_benchmark_controller_continuous_session_tools_exact_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Continuous mode is the counterpart of the sequential per-stage tool test.

    Where sequential mode opens one session per stage with that stage's
    tools, continuous mode opens a single session that the agent drives
    through every stage by itself. That single session must therefore
    expose:
      * the globally allowed tool set,
      * every stage's stage-specific tools (no per-stage isolation),
      * every non-NONE stage goal,
      * the navigation tools (`advance_to_next_task`,
        `return_to_previous_task`) so the agent can move between stages.
    """

    ALLOWED_TOOLS_OVERRIDE = {"read_file", "list_files", "list_tasks", "advance_to_next_task", "return_to_previous_task", "get_current_task_description", "get_task_summary", "task_handoff_summary", "list_previous_task_summaries"}

    monkeypatch.setattr(
        "src.models.tools.GLOBAL_ALLOWED_TOOLS", ALLOWED_TOOLS_OVERRIDE
    )

    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path / "workspace")
    benchmark_configuration.task.turn_type = BenchmarkTurnType.CONTINUOUS
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE
    prepared_workspace = tmp_path / "workspace" / benchmark_configuration.task.benchmark_name
    prepared_workspace.mkdir(parents=True, exist_ok=True)
    (prepared_workspace / "metrics").mkdir(parents=True, exist_ok=True)
    benchmark_configuration.task.prepared_workspace = prepared_workspace

    session_tool_calls: list[list[str]] = []

    client = _ContinuousTrackingClient(
        model_name="fake-model",
        models=[ModelSelectionOption(id="test-model", name="test-model")],
        session_tool_calls=session_tool_calls,
    )
    model_manager = _ContinuousModelManager(client)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = model_manager  # type: ignore[assignment]

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    # Continuous mode must create exactly one session for the whole benchmark,
    # in contrast to sequential mode which creates one per stage.
    assert len(session_tool_calls) == 1, (
        f"Expected exactly 1 continuous session, got {len(session_tool_calls)}"
    )

    actual_session_tools = set(session_tool_calls[0])

    # The single session must expose every stage's tools and goals plus the
    # navigation tools, joined with the global allowed set.
    expected_session_tools = ALLOWED_TOOLS_OVERRIDE.union({
        "write_file", "cargo_build"
    })

    assert actual_session_tools == expected_session_tools, (
        f"Continuous session tools mismatch.\n"
        f"Expected: {expected_session_tools}\n"
        f"Actual: {actual_session_tools}"
    )

    # Navigation tools must be present so the agent can advance/return on its own.
    assert "advance_to_next_task" in actual_session_tools
    assert "return_to_previous_task" in actual_session_tools
