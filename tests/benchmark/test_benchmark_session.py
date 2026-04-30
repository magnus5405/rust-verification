from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from src.benchmark.benchmark_session import (
    BenchmarkStreamHandler,
    HeadlessBenchmarkBridge,
    aeneas_mcp_server,
    iter_benchmark_session_trace_lines,
    run_copilot_benchmark_session,
)
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.model_interface import SDKSessionEventType
from src.models.model_manager import ModelManager
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


def _make_lean_project(path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")
    (path / "lakefile.toml").write_text('name = "run_001"\nversion = "0.1.0"\n', encoding="utf-8")


def test_aeneas_mcp_server_normalizes_project_path(tmp_path) -> None:
    project = tmp_path / "workspace" / "proofs"
    _make_lean_project(project)

    config = aeneas_mcp_server("rust_code_aeneas", project / ".")
    server = config["lean-lsp"]

    assert server["command"] == sys.executable
    assert server["args"][:2] == ["-m", "src.benchmark.benchmark_session"]
    assert server["args"][-1] == str(project.resolve())
    assert server["env"]["LEAN_PROJECT_PATH"] == str(project.resolve())


class _CollectingBridge(HeadlessBenchmarkBridge):
    def __init__(self) -> None:
        super().__init__()
        self.visible: list[tuple[str, str]] = []

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        self.visible.append((rich_markup, css_class))


def _event(event_type: SDKSessionEventType, data: object) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, data=data)


def test_stream_handler_displays_permission_denial_instead_of_write_success() -> None:
    bridge = _CollectingBridge()
    log_lines: list[str] = []
    handler = BenchmarkStreamHandler(
        bridge=bridge,
        step_mode="rust_code_aeneas",
        bench_log=log_lines.append,
    )

    handler(
        _event(
            SDKSessionEventType.TOOL_EXECUTION_START,
            SimpleNamespace(
                tool_name="write_file",
                tool_call_id="call_1",
                arguments={"path": "src/lib.rs", "content": "pub fn f() {}\n"},
            ),
        )
    )
    handler(
        _event(
            SDKSessionEventType.PERMISSION_REQUESTED,
            SimpleNamespace(
                request_id="perm_1",
                permission_request=SimpleNamespace(
                    tool_call_id="call_1",
                    tool_name="write_file",
                    kind="custom-tool",
                ),
            ),
        )
    )
    handler(
        _event(
            SDKSessionEventType.PERMISSION_COMPLETED,
            SimpleNamespace(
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
    handler(
        _event(
            SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
            SimpleNamespace(tool_call_id="call_1", tool_name=None, result=None),
        )
    )

    rendered = "\n".join(log_lines)
    assert "write_file request denied by permission handler" in rendered
    assert "Denied write to 'src/lib.rs'" in rendered
    assert "[green]✔" not in rendered
    assert "pub fn f()" not in rendered


def test_permission_trace_lines_include_decision_context() -> None:
    requested = iter_benchmark_session_trace_lines(
        _event(
            SDKSessionEventType.PERMISSION_REQUESTED,
            SimpleNamespace(
                request_id="perm_1",
                permission_request=SimpleNamespace(
                    tool_call_id="call_1",
                    tool_name="write_file",
                    kind="custom-tool",
                ),
            ),
        )
    )
    completed = iter_benchmark_session_trace_lines(
        _event(
            SDKSessionEventType.PERMISSION_COMPLETED,
            SimpleNamespace(
                request_id="perm_1",
                result=SimpleNamespace(kind="denied-by-rules"),
            ),
        )
    )

    assert "request_id='perm_1'" in requested[0]
    assert "tool='write_file'" in requested[0]
    assert "call_id='call_1'" in requested[0]
    assert "kind='denied-by-rules'" in completed[0]


class _DummyPipeline:
    def __init__(self) -> None:
        self.logger = None

    def set_logger(self, logger) -> None:
        self.logger = logger

    def get_system_prompt(self) -> str:
        return "system"

    def get_user_prompt(self) -> str:
        return "user"


class _StubModelManager(ModelManager):
    def __init__(self, path: Path) -> None:
        self._logger = lambda _msg: None
        self.session_cfg = None
        pipeline, handler, _, _ = build_mock_pipeline_handler_runtime_runner(path)
        self.pipeline=pipeline
        self.permission_handler=handler

    def set_pipeline(self, pipeline) -> None:
        self.pipeline = pipeline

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
    _make_lean_project(workspace / "proofs")
    pipeline = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)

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
    assert model_manager.session_cfg.get_mcp_servers() == aeneas_mcp_server(
        pipeline_mode,
        str(workspace) + "/proofs",
    )
    assert outcome.session_error == "session stopped for test"


@pytest.mark.asyncio
async def test_run_copilot_benchmark_session_fails_when_lean_workspace_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    pipeline = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)

    monkeypatch.setattr(
        "src.benchmark.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )

    outcome = await run_copilot_benchmark_session(
        modelManager=model_manager,
        sdk="copilot",
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        pipeline_mode="rust_code_aeneas",
        model_id="gpt-5.3-codex",
        reasoning="low",
        task_definition_id="addition",
        specialist_runner=lambda _tool, _prompt: None,
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
    )

    assert outcome.session_error is not None
    assert outcome.session_error.startswith("Lean workspace failed to load:")
    assert model_manager.session_cfg is None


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
    model_manager = _StubModelManager(tmp_path)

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
    assert model_manager.session_cfg.excluded_tools == ["task"]
    assert model_manager.session_cfg.subagent_configurations == []
    assert outcome.session_error == "session stopped for test"
