from __future__ import annotations
from pathlib import Path
from typing import Any, Callable, Optional, cast

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType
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
from src.models.request_handler import StateAwareToolRequestHandler
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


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


class _FakeModelManager(ModelManager):
    def __init__(self, available_clients: list[str], available_models: dict[str, list[str]]) -> None:
        self._available_clients = available_clients
        self._available_models = available_models
        self._permission_handler: StateAwareToolRequestHandler | None = None
        self.requested_model_name: str | None = None

    def get_available_clients(self) -> list[str]:
        return list(self._available_clients)

    def get_client(self, client_id: str) -> SDKClient:
        models = self._available_models.get(client_id, [])
        model_options = [ModelSelectionOption(id=model_id, name=model_id) for model_id in models]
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
    def __init__(self, available_clients: list[str], available_models: dict[str, list[str]]) -> None:
        super().__init__(available_clients=available_clients, available_models=available_models)
        self.create_session_called = False
        self.last_session_cfg: SessionConfiguration | None = None
        self.created_session: SDKSession | None = None

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        self.create_session_called = True
        self.last_session_cfg = session_cfg
        self.created_session = _FakeSession()
        self._session = self.created_session


@pytest.mark.asyncio
async def test_benchmark_controller_loads_mock_pipeline_and_exposes_active_view(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    benchmark_view: BenchmarkView = await controller.start_with_configuration(
        config=benchmark_configuration
    )


    assert benchmark_view.is_benchmark_active() is True

@pytest.mark.asyncio
async def test_benchmark_controller_creates_work_directory(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    expected_work_dir: Path = benchmark_configuration.workspace_root / benchmark_configuration.task.benchmark_name
    assert expected_work_dir.exists() and expected_work_dir.is_dir()


@pytest.mark.asyncio
async def test_benchmark_controller_initializes_pipeline_with_continuous_or_sequental_execution(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    expected_pipeline_type = benchmark_configuration.task.turn_type.value
    actual_pipeline_type = controller._pipeline.turn_type.value #type: ignore
    assert expected_pipeline_type == actual_pipeline_type

@pytest.mark.asyncio
async def test_benchmark_controller_initializes_permission_handler_when_pipeline_is_bound(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore[method-assign]
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    _ = await controller.start_with_configuration(config=benchmark_configuration)

    assert controller._model_manager.get_permission_handler() is not None #type: ignore


@pytest.mark.asyncio
async def test_benchmark_controller_raises_for_unknown_client(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.model.client_id = "missing_client"

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore[method-assign]
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )

    with pytest.raises(
        RuntimeError,
        match="Client 'missing_client' specified in the configuration is not available",
    ):
        await controller.start_with_configuration(config=benchmark_configuration)


@pytest.mark.asyncio
async def test_benchmark_controller_raises_for_unknown_model(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.model.model_name = "unknown-model"

    controller = BenchmarkController(callback=lambda x: print(x))
    fake_manager = _FakeModelManager(
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    controller._model_manager = fake_manager #type: ignore[method-assign]

    with pytest.raises(
        RuntimeError,
        match="Model 'unknown-model' is not available for client 'fake_client'",
    ):
        await controller.start_with_configuration(config=benchmark_configuration)


@pytest.mark.asyncio
async def test_benchmark_controller_creates_session_configuration_and_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    manager = _SessionSpyModelManager(
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    controller._model_manager = manager #type: ignore

    captured: dict[str, Any] = {}

    async def _fake_session_run(**kwargs: Any) -> BenchmarkSessionOutcome:
        captured.update(kwargs)
        return BenchmarkSessionOutcome()

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_copilot_benchmark_session",
        _fake_session_run,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    controller_pipeline: Pipeline = controller._pipeline #type: ignore[method-assign]

    assert captured["sdk"] == benchmark_configuration.model.client_id
    assert captured["provider_id"] == benchmark_configuration.model.profile_id
    assert captured["model_id"] == benchmark_configuration.model.model_name
    assert captured["pipeline_state"] is controller_pipeline
    assert captured["turn_type"] == benchmark_configuration.task.turn_type


@pytest.mark.asyncio
async def test_benchmark_controller_initializes_tools(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )

    await controller.start_with_configuration(config=benchmark_configuration)

    assert hasattr(controller, "_available_tools")
    available_tools = controller._available_tools #type: ignore
    assert isinstance(available_tools, list)
    assert len(available_tools) > 0


@pytest.mark.asyncio
async def test_benchmark_controller_uses_continuous_task_when_turn_type_continuous(
    tmp_path: Path,
) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore[method-assign]
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )

    calls: list[str] = []

    async def _run_continuous(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("continuous")
        return BenchmarkSessionOutcome()

    async def _run_sequential(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("sequential")
        return BenchmarkSessionOutcome()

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

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore[method-assign]
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )

    calls: list[str] = []

    async def _run_continuous(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("continuous")
        return BenchmarkSessionOutcome()

    async def _run_sequential(
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        del config, workspace, view
        calls.append("sequential")
        return BenchmarkSessionOutcome()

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

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  
        available_clients=["fake_client"],
        available_models={"fake_client": ["fake-model"]},
    )
    calls: list[dict[str, Any]] = []

    async def _fake_session_run(**kwargs: Any) -> BenchmarkSessionOutcome:
        calls.append(dict(kwargs))
        return BenchmarkSessionOutcome(pipeline_state=kwargs["pipeline_state"])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_copilot_benchmark_session",
        _fake_session_run,
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert len(calls) == controller._pipeline.get_total_steps()
    assert all(call["lean_retry_max_turns"] == 1 for call in calls)
    assert all(call["turn_type"] == BenchmarkTurnType.SEQUENTIAL for call in calls)
    assert all(call["pipeline_state"] is controller._pipeline for call in calls)
    assert "advance_to_next_task" not in calls[0]["tool_names"]
    assert "cargo_build" not in calls[0]["tool_names"]
    assert "cargo_build" in calls[1]["tool_names"]
    assert "sequential benchmark stage 2/" in calls[1]["user_prompt_override"]


@pytest.mark.asyncio
async def test_benchmark_controller_logs_hax_cache_status_on_startup(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    controller = BenchmarkController(callback=lambda x: print(x))
    lines: list[str] = []

    await controller._prepare_verification_workspace(  # noqa: SLF001
        tmp_path,
        benchmark_configuration.task.verification_method,
        lines.append,
    )

    assert lines
    assert lines[0].startswith("Hax mode: Lean warm package cache")
