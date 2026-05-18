"""Regression test for sequential Aeneas MCP tool availability."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    WireApiKind,
)
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ModelSelectionOption,
    SDKClient,
    SDKSession,
    SessionConfiguration,
)
from src.models.model_manager import ModelManager
from src.models.request_handler import StateAwareToolRequestHandler
from src.utils.client_id import SDKClientKind


def _make_lean_project(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")
    (path / "lakefile.toml").write_text(
        'name = "run_001"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )


class _FakeClient(SDKClient):
    def __init__(self, model_name: str, models: list[str]) -> None:
        super().__init__(model_name=model_name, config=None)
        self.model_name = model_name
        self.models = [ModelSelectionOption(id=model_id, name=model_id) for model_id in models]

    def get_token_usage(self) -> dict[str, int] | None:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return self.models

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
        del session_cfg
        return None

    async def stop_session(self) -> None:
        return None

    def get_session(self) -> SDKSession | None:
        return None


class _CapturingModelManager(ModelManager):
    def __init__(self) -> None:
        self.session_cfg: SessionConfiguration | None = None
        self._permission_handler: StateAwareToolRequestHandler | None = None
        self._pipeline: Pipeline | None = None

    def get_available_clients(self) -> list[str]:
        return [SDKClientKind.COPILOT_CLIENT]

    def get_client(self, client_id: str) -> SDKClient:
        return _FakeClient(model_name=client_id, models=["fake-model"])

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline
        self._permission_handler = StateAwareToolRequestHandler(
            lambda _msg: None,
            pipeline,
            pipeline.get_workspace(),
        )

    def get_benchmark_logger(self) -> Callable[[str], None]:
        return lambda _msg: None

    def set_permission_logger(self, logger: Callable[[str], None]) -> None:
        del logger

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        if self._permission_handler is None:
            raise RuntimeError("Permission handler is not configured; set a pipeline first.")
        return self._permission_handler

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        self.session_cfg = session_cfg
        raise RuntimeError("session stopped for test")

    def get_active_session(self) -> None:
        return None

    async def stop_session(self) -> None:
        return None


@pytest.mark.asyncio
async def test_sequential_aeneas_proof_stage_exposes_lean_lsp_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sequential Aeneas proof stages should include lean-lsp MCP servers."""

    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    _make_lean_project(workspace / "proofs")

    model_configuration = ModelConfiguration(
        model_name="fake-model",
        provider=ProviderConfig(
            provider_id="copilot",
            provider_kind=SDKProviderKind.COPILOT,
            wire_api=WireApiKind.COMPLETIONS,
            api_key=None,
            base_url=None,
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
    )
    task_configuration = TaskConfiguration(
        benchmark_name="run_001",
        task_type=PipelineType.RUST_CODE_AENEAS,
        turn_type=BenchmarkTurnType.SEQUENTIAL,
        task_id="increment",
        verification_method="aeneas",
        input_type="rust_code",
        prepared_workspace=workspace,
    )
    config = BenchmarkConfiguration(
        models=ModelProfile(profile_id="fake", main_model=model_configuration),
        task=task_configuration,
        max_retries=0,
        workspace_root=tmp_path,
    )

    class _FakeTaskLoader:
        def resolve(self, task_id: str) -> SimpleNamespace:
            return SimpleNamespace(
                task_id=task_id,
                name="Increment",
                input_type="rust_code",
                verification_method="aeneas",
            )

        @staticmethod
        def materialize(**_kwargs: object) -> None:
            return None

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.PredefinedTaskLoader",
        _FakeTaskLoader,
    )

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.BenchmarkController._start_verification_workspace_prewarm",
        lambda *_args, **_kwargs: None,
    )

    original_initialize = BenchmarkController._initialize_controller_state

    def _patched_initialize(
        self: BenchmarkController, cfg: BenchmarkConfiguration, ws: Path
    ) -> None:
        original_initialize(self, cfg, ws)
        for idx, step in enumerate(self._pipeline.steps):
            if step.stage_name == "aeneas_proof":
                self._pipeline._active_step = idx
                break

    monkeypatch.setattr(
        BenchmarkController,
        "_initialize_controller_state",
        _patched_initialize,
    )

    controller = BenchmarkController(callback=lambda _msg: None)
    controller._model_manager = _CapturingModelManager()  # type: ignore[assignment]

    view = await controller.start_with_configuration(config)
    await view.wait()

    session_cfg = controller._model_manager.session_cfg
    assert session_cfg is not None

    # Expect lean-lsp MCP servers during the Aeneas proof stage. This assertion
    # fails today because the session config does not include them.
    assert "lean-lsp" in session_cfg.get_mcp_servers()


@pytest.mark.asyncio
async def test_continuous_aeneas_exposes_lean_lsp_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Continuous Aeneas runs should include lean-lsp MCP servers."""

    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    _make_lean_project(workspace / "proofs")

    model_configuration = ModelConfiguration(
        model_name="fake-model",
        provider=ProviderConfig(
            provider_id="copilot",
            provider_kind=SDKProviderKind.COPILOT,
            wire_api=WireApiKind.COMPLETIONS,
            api_key=None,
            base_url=None,
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
    )
    task_configuration = TaskConfiguration(
        benchmark_name="run_001",
        task_type=PipelineType.RUST_CODE_AENEAS,
        turn_type=BenchmarkTurnType.CONTINUOUS,
        task_id="increment",
        verification_method="aeneas",
        input_type="rust_code",
        prepared_workspace=workspace,
    )
    config = BenchmarkConfiguration(
        models=ModelProfile(profile_id="fake", main_model=model_configuration),
        task=task_configuration,
        max_retries=0,
        workspace_root=tmp_path,
    )

    class _FakeTaskLoader:
        def resolve(self, task_id: str) -> SimpleNamespace:
            return SimpleNamespace(
                task_id=task_id,
                name="Increment",
                input_type="rust_code",
                verification_method="aeneas",
            )

        @staticmethod
        def materialize(**_kwargs: object) -> None:
            return None

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.PredefinedTaskLoader",
        _FakeTaskLoader,
    )

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.BenchmarkController._start_verification_workspace_prewarm",
        lambda *_args, **_kwargs: None,
    )

    controller = BenchmarkController(callback=lambda _msg: None)
    controller._model_manager = _CapturingModelManager()  # type: ignore[assignment]

    view = await controller.start_with_configuration(config)
    await view.wait()

    session_cfg = controller._model_manager.session_cfg
    assert session_cfg is not None

    # Expect lean-lsp MCP servers in continuous Aeneas sessions.
    assert "lean-lsp" in session_cfg.get_mcp_servers()
