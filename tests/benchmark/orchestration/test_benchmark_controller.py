from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Callable, Optional, cast

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
)
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ModelSelectionOption,
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
)
from src.models.model_manager import ModelManager
from src.models.tools import ToolRuntime
from src.models.request_handler import StateAwareToolRequestHandler
from src.benchmark.workspace import BenchmarkWorkspace
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import (
    get_mock_benchmark_configuration,
    prepare_workspace,
)


class _FakeClient(SDKClient):
    def __init__(self, model_name: str, models: list[ModelSelectionOption]) -> None:
        super().__init__(model_name=model_name, config=None)
        self._models = models

    def get_token_usage(self) -> Optional[dict[str, int]]:
        return None

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
        del session_cfg
        return None

    async def stop_session(self) -> None:
        return None

    def get_session(self) -> SDKSession | None:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return list(self._models)


class _FakeSession(SDKSession):
    def __init__(self) -> None:
        self.abort_calls = 0
        self._handlers: list[Callable[[SDKSessionEvent], None]] = []

    async def send(self, payload: SDKSessionPayload) -> None:
        del payload
        for handler in list(self._handlers):
            handler(
                SDKSessionEvent(
                    type=SDKSessionEventType.ASSISTANT_MESSAGE,
                    data=type("MessageData", (), {"content": "ok"})(),
                )
            )
            handler(SDKSessionEvent(type=SDKSessionEventType.SESSION_IDLE, data=object()))

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        self._handlers.append(handler)

        def _unsubscribe() -> None:
            if handler in self._handlers:
                self._handlers.remove(handler)
            return None

        return _unsubscribe

    async def send_message(self, message: str) -> None:
        del message

    async def receive_message(self) -> str:
        return "ok"

    async def abort(self) -> None:
        self.abort_calls += 1

    async def send_and_wait(self, payload: SDKSessionPayload) -> None:
        del payload


class _AutoAdvanceSession(SDKSession):
    def __init__(
        self,
        session_cfg: SessionConfiguration,
        event_log: list[str],
        advance_steps: list[int],
    ) -> None:
        self._handlers: list[Callable[[SDKSessionEvent], None]] = []
        self._event_log = event_log
        self._advance_steps = advance_steps
        self._advance_tool = next(
            (tool for tool in session_cfg.tools if tool.name == "advance_to_next_task"),
            None,
        )
        first_tool = next(iter(session_cfg.tools), None)
        self._pipeline = (
            self._advance_tool.runtime.pipeline
            if self._advance_tool is not None
            else (first_tool.runtime.pipeline if first_tool is not None else None)
        )

    async def send(self, payload: SDKSessionPayload) -> None:
        del payload
        if self._advance_tool and self._pipeline is not None:
            if self._pipeline.get_current_step_index() == 0:
                self._event_log.append("advance")
                await self._advance_tool.callable(self._advance_tool.paramtypes())
                self._advance_steps.append(self._pipeline.get_current_step_index())
        self._event_log.append("idle")
        idle_data = type(
            "IdleData",
            (),
            {"background_tasks": type("BackgroundTasks", (), {"agents": [], "shells": []})()},
        )()
        for handler in list(self._handlers):
            handler(SDKSessionEvent(type=SDKSessionEventType.SESSION_IDLE, data=idle_data))

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        self._handlers.append(handler)

        def _unsubscribe() -> None:
            if handler in self._handlers:
                self._handlers.remove(handler)
            return None

        return _unsubscribe

    async def send_message(self, message: str) -> None:
        del message

    async def receive_message(self) -> str:
        return "ok"

    async def abort(self) -> None:
        return None

    async def send_and_wait(self, payload: SDKSessionPayload) -> None:
        await self.send(payload)


class _FakeModelManager(ModelManager):
    def __init__(
        self, available_clients: list[str], available_models: dict[str, list[str]]
    ) -> None:
        self._available_clients = available_clients
        self._available_models = available_models
        self._permission_handler: StateAwareToolRequestHandler | None = None
        self.requested_model_name: str | None = None

    async def start_all_clients(self) -> None:
        return None

    def get_available_clients(self) -> list[str]:
        return list(self._available_clients)

    def get_client(self, client_id: str) -> SDKClient:
        models = self._available_models.get(client_id, [])
        model_options = [
            ModelSelectionOption(id=model_id, name=model_id, supported_reasoning_efforts=[])
            for model_id in models
        ]
        return _FakeClient(model_name=client_id, models=model_options)

    def set_pipeline(self, pipeline: Pipeline) -> None:
        del pipeline
        self._permission_handler = cast(StateAwareToolRequestHandler, object())

    def create_workspace(
        self,
        name: str,
        input_type: str = "rust_code",
        verification_method: str = "aeneas",
        overwrite: bool = False,
    ) -> Path:
        del input_type, verification_method, overwrite
        return Path(name)

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        if self._permission_handler is None:
            raise RuntimeError("Permission handler is not configured; set a pipeline first.")
        return self._permission_handler


class _SessionSpyModelManager(_FakeModelManager):
    def __init__(
        self, available_clients: list[str], available_models: dict[str, list[str]]
    ) -> None:
        super().__init__(available_clients=available_clients, available_models=available_models)
        self.create_session_called = False
        self.last_session_cfg: SessionConfiguration | None = None
        self.created_session: SDKSession | None = None

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        self.create_session_called = True
        self.last_session_cfg = session_cfg
        self.created_session = _FakeSession()
        self._session = self.created_session


class _AutoAdvanceClient(SDKClient):
    def __init__(
        self,
        model_name: str,
        models: list[ModelSelectionOption],
        session_tools_log: list[list[str]],
        session_event_logs: list[list[str]],
        advance_steps: list[int],
    ) -> None:
        super().__init__(model_name=model_name, config=None)
        self._models = models
        self._session: SDKSession | None = None
        self._session_tools_log = session_tools_log
        self._session_event_logs = session_event_logs
        self._advance_steps = advance_steps

    def get_token_usage(self) -> Optional[dict[str, int]]:
        return None

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
        self._session_tools_log.append([tool.name for tool in session_cfg.tools])
        event_log: list[str] = []
        self._session_event_logs.append(event_log)
        self._session = _AutoAdvanceSession(session_cfg, event_log, self._advance_steps)
        return self._session

    async def stop_session(self) -> None:
        return None

    def get_session(self) -> SDKSession | None:
        return self._session

    async def list_models(self) -> list[ModelSelectionOption]:
        return list(self._models)


class _AutoAdvanceModelManager(ModelManager):
    def __init__(self, client: SDKClient) -> None:
        self._logger = self.fake_logger
        self._clients = {"copilot": client}
        self._session: SDKSession | None = None
        self._active_client_id: str | None = None
        self._active_workspace: Path | None = None
        self._workspace_mgr = BenchmarkWorkspace()
        self._permission_handler: StateAwareToolRequestHandler | None = None

    def fake_logger(self, x: str) -> None:
        print(x)


@pytest.mark.asyncio
async def test_benchmark_controller_loads_mock_pipeline_and_exposes_active_view(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    benchmark_view: BenchmarkView = await controller.start_with_configuration(
        config=benchmark_configuration
    )

    assert benchmark_view.is_benchmark_active() is True


@pytest.mark.asyncio
async def test_benchmark_controller_creates_work_directory(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    expected_work_dir: Path = (
        benchmark_configuration.workspace_root / benchmark_configuration.task.benchmark_name
    )
    assert expected_work_dir.exists() and expected_work_dir.is_dir()


@pytest.mark.asyncio
async def test_benchmark_controller_skips_predefined_loader_for_manual_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.benchmark_name = "manual-rust"
    benchmark_configuration.task.task_id = ""
    benchmark_configuration.task.input_type = "rust_code"
    benchmark_configuration.task.input_text = "pub fn manual() {}"

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )

    def _unexpected_resolve(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("manual input should not resolve a predefined task")

    async def _run_continuous(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        return BenchmarkSessionOutcome(pipeline_record=[])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.PredefinedTaskLoader.resolve",
        _unexpected_resolve,
    )
    controller.run_continuous_benchmark = _run_continuous  # type: ignore[method-assign]

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    workspace = tmp_path / "manual-rust"
    assert (workspace / "src" / "lib.rs").read_text(encoding="utf-8") == "pub fn manual() {}"
    assert (workspace / "input.rs").read_text(encoding="utf-8") == "pub fn manual() {}"


@pytest.mark.asyncio
async def test_benchmark_controller_initializes_pipeline_with_continuous_or_sequental_execution(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    expected_pipeline_type = benchmark_configuration.task.turn_type.value
    actual_pipeline_type = controller._pipeline.turn_type.value  # type: ignore
    assert expected_pipeline_type == actual_pipeline_type


@pytest.mark.asyncio
async def test_benchmark_controller_initializes_permission_handler_when_pipeline_is_bound(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    assert controller._model_manager.get_permission_handler() is not None  # type: ignore


@pytest.mark.asyncio
async def test_benchmark_controller_raises_for_unknown_client(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.models.main_model.client_id = cast(SDKClientKind, "missing_client")

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )

    with pytest.raises(
        RuntimeError,
        match="Client 'missing_client' specified in the configuration is not available",
    ):
        await controller.start_with_configuration(config=benchmark_configuration)


@pytest.mark.asyncio
async def test_benchmark_controller_raises_for_unknown_model(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.models.main_model.model_name = "unknown-model"

    controller = BenchmarkController(callback=lambda x: print(x))
    fake_manager = _FakeModelManager(
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    controller._model_manager = fake_manager  # type: ignore[method-assign]

    with pytest.raises(
        RuntimeError,
        match=r"Model 'unknown-model' is not available for client '.*COPILOT.*'",
    ):
        await controller.start_with_configuration(config=benchmark_configuration)


@pytest.mark.asyncio
async def test_benchmark_controller_creates_session_configuration_and_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    prepare_workspace(benchmark_configuration, tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    manager = _SessionSpyModelManager(
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )
    controller._model_manager = manager  # type: ignore

    captured: dict[str, Any] = {}
    capabilities = object()

    async def _fake_session_run(**kwargs: Any) -> BenchmarkSessionOutcome:
        captured.update(kwargs)
        return BenchmarkSessionOutcome(pipeline_record=[])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _fake_session_run,
    )
    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.discover_model_capabilities_for_provider",
        lambda *_args, **_kwargs: capabilities,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    controller_pipeline: Pipeline = controller._pipeline  # type: ignore[method-assign]

    assert captured["sdk"] == benchmark_configuration.models.main_model.client_id
    assert captured["model_configuration"] == benchmark_configuration.models.main_model
    assert captured["task_configuration"] == benchmark_configuration.task
    assert captured["model_capabilities"] is capabilities
    assert captured["pipeline_state"] is controller_pipeline
    assert captured["turn_type"] == benchmark_configuration.task.turn_type


@pytest.mark.asyncio
async def test_benchmark_controller_initializes_tools(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )

    await controller.start_with_configuration(config=benchmark_configuration)

    assert hasattr(controller, "_available_tools")
    available_tools = controller._available_tools  # type: ignore
    assert isinstance(available_tools, list)
    assert len(available_tools) > 0


@pytest.mark.asyncio
async def test_benchmark_controller_uses_continuous_task_when_turn_type_continuous(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    prepare_workspace(benchmark_configuration, tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )

    calls: list[str] = []

    async def _run_continuous(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("continuous")
        return BenchmarkSessionOutcome(pipeline_record=[])

    async def _run_sequential(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("sequential")
        return BenchmarkSessionOutcome(pipeline_record=[])

    controller.run_continuous_benchmark = _run_continuous  # type: ignore[method-assign]
    controller.run_sequential_benchmark = _run_sequential  # type: ignore[method-assign]

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert calls == ["continuous"]


@pytest.mark.asyncio
async def test_benchmark_controller_uses_sequential_task_when_turn_type_sequential(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    prepare_workspace(benchmark_configuration, tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=["copilot"],
        available_models={"copilot": ["fake-model"]},
    )

    calls: list[str] = []

    async def _run_continuous(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("continuous")
        return BenchmarkSessionOutcome(pipeline_record=[])

    async def _run_sequential(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("sequential")
        return BenchmarkSessionOutcome(pipeline_record=[])

    controller.run_continuous_benchmark = _run_continuous  # type: ignore[method-assign]
    controller.run_sequential_benchmark = _run_sequential  # type: ignore[method-assign]

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert calls == ["sequential"]


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_runs_one_session_per_stage_with_scoped_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    prepare_workspace(benchmark_configuration, tmp_path)

    session_tool_logs: list[list[str]] = []
    session_event_logs: list[list[str]] = []
    advance_steps: list[int] = []
    session_prompts: list[str] = []

    client = _AutoAdvanceClient(
        model_name="copilot",
        models=[
            ModelSelectionOption(id="fake-model", name="fake-model", supported_reasoning_efforts=[])
        ],
        session_tools_log=session_tool_logs,
        session_event_logs=session_event_logs,
        advance_steps=advance_steps,
    )
    controller = BenchmarkController(callback=lambda _x: None)
    controller._model_manager = _AutoAdvanceModelManager(client)  # type: ignore[method-assign]

    original_send = _AutoAdvanceSession.send

    async def _capture_prompt(
        session: _AutoAdvanceSession,
        payload: SDKSessionPayload,
    ) -> None:
        session_prompts.append(payload["prompt"])
        if session._pipeline is not None:
            session._pipeline.current_stage_passed = True
        await original_send(session, payload)

    async def _noop_persist_metrics(**_kwargs: object) -> None:
        return None

    monkeypatch.setattr(_AutoAdvanceSession, "send", _capture_prompt)
    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.persist_benchmark_metrics",
        _noop_persist_metrics,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert len(session_tool_logs) == controller._pipeline.get_total_steps()  # type: ignore[method-assign]
    assert "cargo_build" not in session_tool_logs[0]
    assert "cargo_build" in session_tool_logs[1]
    assert session_prompts[0].startswith("You are running sequential benchmark stage 1/")
    assert "sequential benchmark stage 2/" in session_prompts[1]


@pytest.mark.asyncio
async def test_benchmark_controller_logs_hax_cache_status_on_startup(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    controller = BenchmarkController(callback=lambda x: print(x))
    lines: list[str] = []

    await controller._prepare_verification_workspace(  # type: ignore[method-assign]
        tmp_path,
        benchmark_configuration.task.verification_method,
        lines.append,
    )

    assert lines
    assert lines[0].startswith("Hax mode: Lean warm package cache")


@pytest.mark.asyncio
async def test_benchmark_controller_starts_hax_prewarm_without_waiting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller = BenchmarkController(callback=lambda _x: None)
    lines: list[str] = []
    started = asyncio.Event()
    release = asyncio.Event()

    async def fake_hax_prewarm(on_output: Callable[[str], None]) -> None:
        started.set()
        await release.wait()
        on_output("fake hax prewarm complete")

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.verification_prewarm.run_hax_prewarm",
        fake_hax_prewarm,
    )

    task = controller._start_verification_workspace_prewarm(tmp_path, "hax", lines.append)  # type: ignore[attr-defined]

    assert task is not None
    assert lines[0].startswith("Hax mode: starting Lean package prewarm")
    await asyncio.wait_for(started.wait(), timeout=1)
    assert not task.done()

    release.set()
    await task
    assert lines[-1] == "fake hax prewarm complete"


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_advances_after_immediate_session_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    prepare_workspace(benchmark_configuration, tmp_path)

    session_tool_logs: list[list[str]] = []
    session_event_logs: list[list[str]] = []
    advance_steps: list[int] = []

    client = _AutoAdvanceClient(
        model_name="copilot",
        models=[
            ModelSelectionOption(id="fake-model", name="fake-model", supported_reasoning_efforts=[])
        ],
        session_tools_log=session_tool_logs,
        session_event_logs=session_event_logs,
        advance_steps=advance_steps,
    )
    controller = BenchmarkController(callback=lambda _x: None)
    controller._model_manager = _AutoAdvanceModelManager(client)  # type: ignore[method-assign]

    original_tool_names = controller._method_tool_names  # type: ignore[method-assign]

    def _tool_names(
        pipeline_mode: str,
        workspace: Path,
        turn_type: BenchmarkTurnType,
        stage_index: int | None = None,
    ) -> set[str]:
        names = original_tool_names(
            pipeline_mode,
            workspace,
            turn_type,
            stage_index=stage_index,
        )
        if stage_index is not None:
            names = set(names)
            names.add("advance_to_next_task")
        return names

    controller._method_tool_names = _tool_names  # type: ignore[method-assign]

    async def _noop_persist_metrics(**_kwargs: object) -> None:
        return None

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.persist_benchmark_metrics",
        _noop_persist_metrics,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert len(session_tool_logs) == 2
    assert "cargo_build" not in session_tool_logs[0]
    assert "cargo_build" in session_tool_logs[1]
    assert session_event_logs[0] == ["advance", "idle"]
    assert session_event_logs[1] == ["idle"]
    assert advance_steps == [1]


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_retries_each_stage_max_retries_times(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that sequential benchmark retries each stage up to max_retries times.

    The fake session ends without error but doesn't pass the stage, forcing a retry.
    After max_retries attempts, the benchmark should abort.
    """
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.max_retries = 3
    prepare_workspace(benchmark_configuration, tmp_path)

    session_create_count = 0
    session_prompts: list[str] = []

    class _RetryFakeSession(SDKSession):
        """Fake session that ends without error but doesn't advance the pipeline."""

        def __init__(self, session_cfg: SessionConfiguration) -> None:
            self._handlers: list[Callable[[SDKSessionEvent], None]] = []
            self._session_cfg = session_cfg

        async def send(self, payload: SDKSessionPayload) -> None:
            nonlocal session_create_count
            session_prompts.append(payload["prompt"])
            # Emit a message and then idle (no error, but stage doesn't pass)
            for handler in list(self._handlers):
                handler(
                    SDKSessionEvent(
                        type=SDKSessionEventType.ASSISTANT_MESSAGE,
                        data=type("MessageData", (), {"content": "retry attempt"})(),
                    )
                )
                # Signal idle without calling advance_to_next_task
                idle_data = type(
                    "IdleData",
                    (),
                    {
                        "background_tasks": type(
                            "BackgroundTasks", (), {"agents": [], "shells": []}
                        )()
                    },
                )()
                handler(SDKSessionEvent(type=SDKSessionEventType.SESSION_IDLE, data=idle_data))

        def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
            self._handlers.append(handler)

            def _unsubscribe() -> None:
                if handler in self._handlers:
                    self._handlers.remove(handler)
                return None

            return _unsubscribe

        async def send_message(self, message: str) -> None:
            del message

        async def receive_message(self) -> str:
            return "ok"

        async def abort(self) -> None:
            pass

        async def send_and_wait(self, payload: SDKSessionPayload) -> None:
            await self.send(payload)

    class _RetryCountingClient(SDKClient):
        def __init__(self, model_name: str, models: list[ModelSelectionOption]) -> None:
            super().__init__(model_name=model_name, config=None)
            self._models = models

        def get_token_usage(self) -> Optional[dict[str, int]]:
            return None

        async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
            nonlocal session_create_count
            session_create_count += 1
            return _RetryFakeSession(session_cfg)

        async def stop_session(self) -> None:
            return None

        def get_session(self) -> None:
            return None

        async def list_models(self) -> list[ModelSelectionOption]:
            return list(self._models)

    class _RetryCountingModelManager(ModelManager):
        def __init__(self, client: SDKClient) -> None:
            self._logger = lambda _x: None
            self._clients = {"copilot": client}
            self._session: SDKSession | None = None
            self._active_client_id: str | None = None
            self._active_workspace: Path | None = None
            self._workspace_mgr = BenchmarkWorkspace()
            self._permission_handler: StateAwareToolRequestHandler | None = None

        def get_permission_handler(self) -> StateAwareToolRequestHandler:
            return cast(StateAwareToolRequestHandler, object())

    client = _RetryCountingClient(
        model_name="copilot",
        models=[
            ModelSelectionOption(id="fake-model", name="fake-model", supported_reasoning_efforts=[])
        ],
    )
    controller = BenchmarkController(callback=lambda _x: None)
    controller._model_manager = _RetryCountingModelManager(client)  # type: ignore[method-assign]

    async def _noop_persist_metrics(**_kwargs: object) -> None:
        return None

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.persist_benchmark_metrics",
        _noop_persist_metrics,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    expected_attempts = benchmark_configuration.max_retries + 1
    assert session_create_count == expected_attempts, (
        f"Expected {expected_attempts} session attempts (max_retries={benchmark_configuration.max_retries}), "
        f"got {session_create_count}"
    )

    assert len(session_prompts) == expected_attempts
    assert "sequential benchmark stage 1/" in session_prompts[0]
    assert all("sequential benchmark stage 1/" in prompt for prompt in session_prompts[1:])


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_passes_handoff_context_to_next_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE
    prepare_workspace(benchmark_configuration, tmp_path)

    controller = BenchmarkController(callback=lambda _x: None)
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )

    session_prompts: list[str] = []

    async def _mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        session_prompts.append(kwargs.get("user_prompt_override", ""))
        pipeline_state = kwargs.get("pipeline_state")
        if pipeline_state is not None:
            if pipeline_state.get_current_step_index() == 0:
                pipeline_state.record_task_handoff_summary("stage_one", "Stage 1 done.")
                pipeline_state.record("cargo_build", 0, "ok", "", duration_seconds=0.0)
                pipeline_state.record("advance_to_next_task", 0, "ok", "", duration_seconds=0.0)
            pipeline_state.current_stage_passed = True
        return BenchmarkSessionOutcome(pipeline_record=[])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _mock_run_benchmark_session,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert len(session_prompts) == 2
    assert "Handoff context from previous stages:\nNo previous stage context yet." in (
        session_prompts[0]
    )
    assert "0: stage_one" in session_prompts[1]


@pytest.mark.asyncio
async def test_run_with_configuration_outcome_captures_tools_tokens_and_duration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    prepare_workspace(benchmark_configuration, tmp_path)

    controller = BenchmarkController(callback=lambda _x: None)
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )

    expected_tools = ["read_file", "write_file"]
    expected_input_tokens = 12
    expected_output_tokens = 34
    expected_min_duration = 0.02
    expected_max_duration = 0.25

    async def _mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        workspace = kwargs["workspace"]
        pipeline_state = kwargs["pipeline_state"]
        runtime = ToolRuntime(workspace=workspace, pipeline=pipeline_state)

        start = time.monotonic()
        await asyncio.sleep(expected_min_duration)
        for tool_name in expected_tools:
            runtime.record(
                tool_name=tool_name,
                exit_code=0,
                stdout="ok",
                stderr="",
                duration_seconds=0.001,
            )
        elapsed = time.monotonic() - start

        return BenchmarkSessionOutcome(
            pipeline_record=list(pipeline_state.log),
            input_tokens=expected_input_tokens,
            output_tokens=expected_output_tokens,
            llm_turn_elapsed_seconds=elapsed,
        )

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _mock_run_benchmark_session,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    outcome = view.get_benchmark_outcome()
    recorded_tools = [record.tool_name for record in outcome.pipeline_record]

    assert recorded_tools == expected_tools
    assert outcome.input_tokens == expected_input_tokens
    assert outcome.output_tokens == expected_output_tokens
    assert outcome.llm_turn_elapsed_seconds >= expected_min_duration
    assert outcome.llm_turn_elapsed_seconds <= expected_max_duration


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_stage_tools_match_allowed_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that in sequential benchmark mode, each stage gets exactly the globally allowed tools plus its stage-specific tools."""
    # Create a temporary pipeline with two stages, each having distinct tools
    pipeline_dir = tmp_path / "pipelines"
    pipeline_dir.mkdir()

    # Stage 1: has tools "stage1_tool_a", "stage1_tool_b"
    # Stage 2: has tools "stage2_tool_x", "stage2_tool_y"
    pipeline_yaml = """
turn_type: sequential
steps:
  - stage_name: "Stage 1"
    goal: "NONE"
    tools: ["stage1_tool_a", "stage1_tool_b"]
    skills: []
  - stage_name: "Stage 2"
    goal: "NONE"
    tools: ["stage2_tool_x", "stage2_tool_y"]
    skills:
  - stage_name: "Stage 3"
    goal: "NONE"
    tools: ["stage3_tool_a", "stage3_tool_b"]
    skills:
"""
    (pipeline_dir / "mock_pipeline.yaml").write_text(pipeline_yaml.strip())

    # Monkeypatch the PIPELINE_DIR to use our temporary directory
    monkeypatch.setattr(
        "src.benchmark.pipeline.PIPELINE_DIR",
        pipeline_dir,
    )

    # Create benchmark configuration using our custom pipeline
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE
    prepare_workspace(benchmark_configuration, tmp_path)

    # Set up controller with fake model manager
    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )

    # Expected global tools (from _method_tool_names)
    global_tools = {
        "read_file",
        "list_files",
        "list_tasks",
        "get_current_task_description",
        "get_task_summary",
        "task_handoff_summary",
        "list_previous_task_summaries",
        "advance_to_next_task",
        "return_to_previous_task",
    }

    # Expected tools for each stage
    expected_stage_0_tools = global_tools.union({"stage1_tool_a", "stage1_tool_b"})
    expected_stage_1_tools = global_tools.union({"stage2_tool_x", "stage2_tool_y"})

    # Mock run_benchmark_session to capture the tool_names argument
    captured_tool_names_per_call = []

    async def _mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        # Capture the tool_names argument
        tool_names = kwargs.get("tool_names", set())
        captured_tool_names_per_call.append(tool_names)
        pipeline_state = kwargs.get("pipeline_state")
        if pipeline_state is not None:
            pipeline_state.current_stage_passed = pipeline_state.get_current_step_index() == 0
        return BenchmarkSessionOutcome(pipeline_record=[])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _mock_run_benchmark_session,
    )

    # Start the benchmark and wait for completion
    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    # Verify that run_benchmark_session was called exactly twice (once per stage)
    assert (
        len(captured_tool_names_per_call) == 2
    ), f"Expected 2 calls, got {len(captured_tool_names_per_call)}"

    # Verify that each call received the correct tool set
    actual_stage_0_tools = captured_tool_names_per_call[0]
    actual_stage_1_tools = captured_tool_names_per_call[1]

    assert (
        actual_stage_0_tools == expected_stage_0_tools
    ), f"Stage 0 tools mismatch.\nExpected: {expected_stage_0_tools}\nActual: {actual_stage_0_tools}"
    assert (
        actual_stage_1_tools == expected_stage_1_tools
    ), f"Stage 1 tools mismatch.\nExpected: {expected_stage_1_tools}\nActual: {actual_stage_1_tools}"
