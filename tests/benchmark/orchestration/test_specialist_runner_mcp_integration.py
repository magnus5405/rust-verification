"""Integration test: SpecialistRunner SessionConfiguration receives MCP server config
when the benchmark workspace contains a Lean proofs/ directory.

Verifies that the SessionConfiguration created inside
SpecialistRunnerFactory.build_runner (line ~481 of specialist_runner.py) includes
the lean-lsp MCP server definition produced by aeneas_mcp_server().
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Optional

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.orchestration.specialist_runner import SpecialistRunnerFactory
from src.benchmark.pipeline import Pipeline
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    WireApiKind,
)
from src.models.model_interface import (
    MCPLocalServerConfig,
    ModelSelectionOption,
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    SDKSessionPayload,
    SessionConfiguration,
)
from src.models.model_manager import ModelManager
from src.models.request_handler import StateAwareToolRequestHandler
from src.utils.client_id import SDKClientKind


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_lean_project(path: Path) -> None:
    """Create a minimal Lean project so aeneas_mcp_server returns a config."""
    path.mkdir(parents=True, exist_ok=True)
    (path / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")
    (path / "lakefile.toml").write_text(
        'name = "run_001"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Fake SDK client that records every SessionConfiguration it sees
# ---------------------------------------------------------------------------


class _RecordingSDKClient(SDKClient):
    """Fake SDKClient that records SessionConfiguration objects passed to create_session."""

    def __init__(self, model_name: str, models: list[str], client_id: str = "copilot"):
        super().__init__(model_name=model_name, config=None)
        self._models = models
        self.client_id = client_id
        self.session_configs: list[SessionConfiguration] = []
        self._session: SDKSession | None = None

    def get_token_usage(self) -> dict[str, int] | None:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return [ModelSelectionOption(id=m, name=m) for m in self._models]

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
        self.session_configs.append(session_cfg)
        self._session = _QuietFakeSession()
        return self._session

    async def stop_session(self) -> None:
        self._session = None

    def get_session(self) -> SDKSession | None:
        return self._session


class _QuietFakeSession(SDKSession):
    """SDKSession fake that accepts events but never fires them back."""

    def __init__(self) -> None:
        self._handlers: list[Callable[[SDKSessionEvent], None]] = []

    async def send(self, payload: SDKSessionPayload) -> None:
        del payload

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        self._handlers.append(handler)

        def _unsubscribe() -> None:
            try:
                self._handlers.remove(handler)
            except ValueError:
                pass

        return _unsubscribe

    async def send_message(self, message: str) -> None:
        del message

    async def receive_message(self) -> str:
        return "ok"

    async def abort(self) -> None:
        pass

    async def send_and_wait(self, payload: SDKSessionPayload) -> None:
        del payload


# ---------------------------------------------------------------------------
# Fake ModelManager
# ---------------------------------------------------------------------------


class _FakeModelManager(ModelManager):
    """ModelManager fake that returns a RecordingSDKClient for every client_id."""

    def __init__(self, models: list[str] | None = None) -> None:
        self._models = models or ["fake-model"]
        self._client = _RecordingSDKClient(
            model_name="fake-model",
            models=self._models,
            client_id=SDKClientKind.COPILOT_CLIENT,
        )
        self._permission_handler: StateAwareToolRequestHandler | None = None
        self._pipeline: Pipeline | None = None

    # -- client access --

    def get_available_clients(self) -> list[str]:
        return [SDKClientKind.COPILOT_CLIENT]

    def get_client(self, client_id: str) -> SDKClient:
        return self._client

    # -- pipeline / permission wiring --

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline
        self._permission_handler = StateAwareToolRequestHandler(
            lambda _msg: None,
            pipeline,
            pipeline.get_workspace(),
        )

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        if self._permission_handler is None:
            raise RuntimeError("Permission handler not configured")
        return self._permission_handler

    def get_benchmark_logger(self) -> Callable[[str], None]:
        return lambda _msg: None

    def set_permission_logger(self, logger: Callable[[str], None]) -> None:
        del logger

    def set_logger(self, logger: Callable[[str], None]) -> None:
        del logger


# ---------------------------------------------------------------------------
# Helpers to build a BenchmarkConfiguration for an aeneas task
# ---------------------------------------------------------------------------


def _aeneas_model_config() -> ModelConfiguration:
    return ModelConfiguration(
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


def _aeneas_benchmark_config(workspace: Path) -> BenchmarkConfiguration:
    """Return a BenchmarkConfiguration for a sequential aeneas rust-code task."""
    model_cfg = _aeneas_model_config()
    return BenchmarkConfiguration(
        models=ModelProfile(
            profile_id="fake",
            main_model=model_cfg,
            subagent_model=model_cfg,  # same client for main + subagent
        ),
        task=TaskConfiguration(
            benchmark_name="run_001",
            task_type=PipelineType.RUST_CODE_AENEAS,
            turn_type=BenchmarkTurnType.SEQUENTIAL,
            task_id="increment",
            verification_method="aeneas",
            input_type="rust_code",
            prepared_workspace=workspace,
        ),
        max_retries=0,
        workspace_root=workspace.parent,
    )


# ---------------------------------------------------------------------------
# The test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_specialist_runner_session_config_includes_mcp_servers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a benchmark workspace has a proofs/ directory, the SessionConfiguration
    created by SpecialistRunnerFactory.build_runner must include the lean-lsp
    MCP server definition."""

    # --- 1. Prepare workspace with a Lean proofs/ directory -------------------
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    _make_lean_project(workspace / "proofs")

    config = _aeneas_benchmark_config(workspace)

    # --- 2. Fake task loader (avoid real predefined-task materialisation) -----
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

    # --- 3. Skip verification prewarm (no real lean toolchain needed) --------
    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.BenchmarkController._start_verification_workspace_prewarm",
        lambda *_args, **_kwargs: None,
    )

    # --- 4. Pin the pipeline to the aeneas_proof stage so the controller -----
    #         creates the SpecialistRunnerFactory with the right context.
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

    # --- 5. Make SpecialistRunnerFactory._send_prompt_and_wait_benchmark_turn -
    #         a no-op so the specialist runner does not hang waiting for events.
    async def _noop_send_wait(
        _session: object,
        _options: dict[str, object],
        debug_log: Callable[[str], None] | None = None,
    ) -> None:
        del debug_log

    monkeypatch.setattr(
        SpecialistRunnerFactory,
        "_send_prompt_and_wait_benchmark_turn",
        _noop_send_wait,
    )

    # --- 6. Intercept run_benchmark_session so that instead of running a -----
    #         full session we directly invoke the specialist runner (which
    #         triggers SessionConfiguration creation via create_session).

    async def _patched_run_benchmark_session(
        specialist_runner: Any = None,
        **_kwargs: object,
    ) -> BenchmarkSessionOutcome:
        # Call the specialist runner so it builds & uses its SessionConfiguration.
        if specialist_runner is not None:
            await specialist_runner("lean-evaluation-unclosed-goals", "verify proof")
        return BenchmarkSessionOutcome(pipeline_record=[])

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _patched_run_benchmark_session,
    )

    # --- 7. Create controller with fake model manager -------------------------
    fake_manager = _FakeModelManager(models=["fake-model"])
    controller = BenchmarkController(
        callback=lambda _msg: None,
        model_manager=fake_manager,  # type: ignore[arg-type]
    )

    # --- 8. Start the benchmark -----------------------------------------------
    view = await controller.start_with_configuration(config)
    await view.wait()

    # --- 9. Assertions --------------------------------------------------------
    # The fake client records every SessionConfiguration passed to create_session.
    recorded = fake_manager._client.session_configs

    # We expect at least one SessionConfiguration (from the specialist runner).
    # It may be the only one because run_benchmark_session was short-circuited.
    assert len(recorded) >= 1, (
        "Expected at least one SessionConfiguration recorded by the fake client, "
        f"got {len(recorded)}"
    )

    # The specialist runner's SessionConfiguration should be the one with
    # mcp_servers populated (the main session's config would also have them,
    # but we short-circuited the main session).
    specialist_cfg = recorded[-1]

    mcp_servers: dict[str, MCPLocalServerConfig] = specialist_cfg.get_mcp_servers()
    assert "lean-lsp" in mcp_servers, (
        f"Expected 'lean-lsp' in mcp_servers, got keys: {list(mcp_servers.keys())}"
    )

    lean_config = mcp_servers["lean-lsp"]
    assert isinstance(lean_config, dict)

    # Verify the MCP server config has the expected shape for a valid running
    # lean-lsp server.
    assert "command" in lean_config, (
        f"lean-lsp config missing 'command': {list(lean_config.keys())}"
    )
    assert "args" in lean_config, (
        f"lean-lsp config missing 'args': {list(lean_config.keys())}"
    )
    assert "tools" in lean_config, (
        f"lean-lsp config missing 'tools': {list(lean_config.keys())}"
    )
    assert len(lean_config["tools"]) > 0, (
        "lean-lsp config has empty tools list"
    )

    # Spot-check a few well-known Lean tools.
    lean_tools: list[str] = lean_config["tools"]
    for expected_tool in ("lean_goal", "lean_verify", "lean_file_outline"):
        assert expected_tool in lean_tools, (
            f"Expected '{expected_tool}' in lean-lsp tools, got: {lean_tools}"
        )
