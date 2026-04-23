from __future__ import annotations

import pytest

from src.benchmark.benchmark_session import (
    HeadlessBenchmarkBridge,
    aeneas_mcp_servers,
    run_copilot_benchmark_session,
)
from src.benchmark.workspace import BenchmarkWorkspace


class _DummyPipeline:
    def __init__(self) -> None:
        self.logger = None

    def set_logger(self, logger) -> None:
        self.logger = logger


class _StubModelManager:
    def __init__(self) -> None:
        self._logger = lambda _msg: None
        self.pipeline = None
        self.permission_handler = None
        self.session_cfg = None

    def set_pipeline(self, pipeline) -> None:
        self.pipeline = pipeline
        self.permission_handler = object()

    def get_permission_handler(self):
        if self.permission_handler is None:
            raise RuntimeError("Permission handler is not configured; set a pipeline first.")
        return self.permission_handler

    def set_permission_logger(self, logger):
        self.permission_logger = logger

    async def create_session(self, session_cfg) -> None:
        self.session_cfg = session_cfg
        raise RuntimeError("session stopped for test")

    def get_active_session(self):
        return None


@pytest.mark.parametrize("pipeline_mode", ["rust_code_aeneas", "natural_language_aeneas"])
@pytest.mark.asyncio
async def test_run_copilot_benchmark_session_binds_pipeline_before_session_creation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    pipeline_mode: str,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    pipeline = _DummyPipeline()
    model_manager = _StubModelManager()

    monkeypatch.setattr(
        "src.benchmark.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )
    outcome = await run_copilot_benchmark_session(
        modelManager=model_manager,
        sdk="copilot",
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        pipeline_mode=pipeline_mode,
        system_prompt="system",
        user_prompt="user",
        model_id="gpt-5.3-codex",
        reasoning="low",
        task_definition_id="addition",
        specialist_runner=lambda _tool, _prompt: None,
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
    )

    assert model_manager.pipeline is pipeline
    assert model_manager.session_cfg is not None
    assert model_manager.session_cfg.permission_handler is model_manager.permission_handler
    assert model_manager.session_cfg.get_config_directory() == workspace / "agent"
    assert model_manager.session_cfg.get_mcp_servers() == {
        "lean-lsp-mcp": {
            "type": "local",
            "command": "uvx",
            "args": ["lean-lsp-mcp"],
            "tools": ["*"],
        }
    }
    assert outcome.session_error == "session stopped for test"


@pytest.mark.parametrize("pipeline_mode", ["rust_code", "natural_language"])
@pytest.mark.asyncio
async def test_run_copilot_benchmark_session_omits_mcp_servers_for_non_aeneas_modes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    pipeline_mode: str,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    pipeline = _DummyPipeline()
    model_manager = _StubModelManager()

    monkeypatch.setattr(
        "src.benchmark.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )
    monkeypatch.setattr(
        "src.benchmark.benchmark_session.custom_agents_config",
        lambda: [],
    )

    outcome = await run_copilot_benchmark_session(
        modelManager=model_manager,
        sdk="copilot",
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        pipeline_mode=pipeline_mode,
        system_prompt="system",
        user_prompt="user",
        model_id="gpt-5.3-codex",
        reasoning="low",
        task_definition_id="addition",
        specialist_runner=lambda _tool, _prompt: None,
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
    )

    assert model_manager.session_cfg is not None
    assert model_manager.session_cfg.get_mcp_servers() == {}
    assert model_manager.session_cfg.get_working_directory() == workspace
    assert model_manager.session_cfg.mcp_servers == aeneas_mcp_servers("rust_code_aeneas")
    assert model_manager.session_cfg.excluded_tools == ["task"]
    assert model_manager.session_cfg.subagent_configurations == []
    assert outcome.session_error == "session stopped for test"
