from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from rich.markdown import Markdown as RichMarkdown

from src.benchmark.orchestration.benchmark_session import (
    BenchmarkStreamHandler,
    DEFAULT_AGENT_EXCLUDED_TOOLS,
    HeadlessBenchmarkBridge,
    aeneas_mcp_server,
    custom_agents_config,
    persist_benchmark_metrics,
    run_benchmark_session,
)
from src.benchmark.benchmark import BenchmarkMetricsCollector
from src.benchmark.orchestration.specialist_runner import SpecialistResponse
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.benchmark.orchestration.benchmark_format import iter_benchmark_session_trace_lines
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.config.config import (
    ModelConfiguration,
    ProviderConfig,
    SDKProviderKind,
    WireApiKind,
)
from src.models.model_interface import SDKSessionEventType, SessionConfiguration
from src.models.model_manager import ModelManager
from src.utils.client_id import SDKClientKind
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner
from src.models.request_handler import StateAwareToolRequestHandler


def _make_lean_project(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")
    (path / "lakefile.toml").write_text('name = "run_001"\nversion = "0.1.0"\n', encoding="utf-8")


def test_aeneas_mcp_server_normalizes_project_path(tmp_path: Path) -> None:
    project = tmp_path / "workspace" / "proofs"
    _make_lean_project(project)

    config = aeneas_mcp_server("rust_code_aeneas", project / ".")
    server = config["lean-lsp"]

    assert server["command"] == sys.executable
    assert server["args"][:2] == ["-m", "src.benchmark.orchestration.benchmark_session"]
    assert server["args"][-1] == str(project.resolve())
    assert server["env"]["LEAN_PROJECT_PATH"] == str(project.resolve())


@pytest.mark.asyncio
async def test_run_benchmark_session_skill_dirs_include_aeneas_root(
    tmp_path: Path,
) -> None:
    """Skill directories should include the Aeneas category root, not only leaf skills."""
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    _make_lean_project(workspace / "proofs")
    pipeline: Any = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)
    task_configuration = _make_task_configuration(
        "rust_code_aeneas",
        PipelineType.RUST_CODE_AENEAS,
    )
    model_configuration = _make_model_configuration()
    skill_names = {"aeneas-lean-core", "lean-lsp-mcp"}

    monkeypatcher = pytest.MonkeyPatch()
    monkeypatcher.setattr(
        "src.benchmark.orchestration.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )
    try:
        await run_benchmark_session(
            modelManager=model_manager,
            sdk=SDKClientKind.COPILOT_CLIENT,
            workspace=workspace,
            workspace_mgr=workspace_mgr,
            reasoning="low",
            model_configuration=model_configuration,
            task_configuration=task_configuration,
            task_definition_id="addition",
            specialist_runner=_noop_specialist_runner,
            system_prompt="You are a helpful verification assistant.",
            tool_names=set(),
            on_tool_output=lambda _line: None,
            stream_bridge=HeadlessBenchmarkBridge(),
            running_started_at=None,
            bench_log_write=lambda _line: None,
            skill_names=skill_names,
            pipeline_state=pipeline,
        )
    finally:
        monkeypatcher.undo()

    assert model_manager.session_cfg is not None
    skill_dirs = [Path(item) for item in model_manager.session_cfg.skill_directories]
    repo_root = Path(__file__).resolve().parents[3]
    expected_root = repo_root / ".github" / "skills" / "aeneas"
    unexpected_leaf = expected_root / "aeneas-lean-core"

    assert unexpected_leaf not in skill_dirs


class _CollectingBridge(HeadlessBenchmarkBridge):
    def __init__(self) -> None:
        super().__init__()
        self.visible: list[tuple[str, str]] = []
        self.progress_calls: list[Any] = []
        self.tool_output_begins: list[str] = []
        self.tool_output_lines: list[str] = []

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        self.visible.append((rich_markup, css_class))

    def begin_tool_output(self, tool_name: str) -> None:
        self.tool_output_begins.append(tool_name)

    def on_tool_output(self, line: str) -> None:
        self.tool_output_lines.append(line)

    def on_pipeline_progress_changed(self, pipeline: Any) -> None:
        self.progress_calls.append(pipeline)


def _event(event_type: SDKSessionEventType, data: object) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, data=data)


def _make_provider_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="test-provider",
        provider_kind=SDKProviderKind.COPILOT,
        wire_api=WireApiKind.COMPLETIONS,
        api_key="sk-test-key",
        base_url="https://api.example.com/v1",
    )


def _make_model_configuration(model_name: str = "gpt-5.3-codex") -> ModelConfiguration:
    return ModelConfiguration(
        model_name=model_name,
        provider=_make_provider_config(),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort=None,
    )


def _make_task_configuration(
    benchmark_name: str,
    task_type: PipelineType,
) -> TaskConfiguration:
    verification_method = "aeneas" if "aeneas" in benchmark_name else "hax"
    input_type = "natural_language" if "natural_language" in benchmark_name else "rust_code"
    return TaskConfiguration(
        benchmark_name=benchmark_name,
        task_type=task_type,
        turn_type=BenchmarkTurnType.CONTINUOUS,
        task_id=benchmark_name,
        verification_method=verification_method,
        input_type=input_type,
    )


async def _noop_specialist_runner(_tool: str, _prompt: str) -> SpecialistResponse:
    return {"content": "", "error": None}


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


def test_stream_handler_routes_subagent_deltas_outside_root_response() -> None:
    bridge = _CollectingBridge()
    log_lines: list[str] = []
    handler = BenchmarkStreamHandler(
        bridge=bridge,
        step_mode="rust_code_hax",
        bench_log=log_lines.append,
    )

    handler(
        _event(
            SDKSessionEventType.SUBAGENT_STARTED,
            SimpleNamespace(
                agent_name="rust-test-writer",
                tool_call_id="task_1",
                agent_id="agent_1",
            ),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="writing tests", parent_tool_call_id="task_1"),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            SimpleNamespace(delta_content="checking edge cases", agent_id="agent_1"),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="root reply"),
        )
    )

    assert handler.state.response_buf == ["root reply"]
    assert handler.state.subagent_message_buffers["rust-test-writer"] == ["writing tests"]
    assert handler.state.subagent_reasoning_buffers["rust-test-writer"] == ["checking edge cases"]
    assert "Subagent rust-test-writer: writing tests" in "\n".join(log_lines)


def test_headless_stream_handler_can_suppress_live_token_deltas() -> None:
    visible: list[str] = []
    log_lines: list[str] = []
    bridge = HeadlessBenchmarkBridge(
        on_visible=visible.append,
        show_stream_deltas=False,
    )
    handler = BenchmarkStreamHandler(
        bridge=bridge,
        step_mode="rust_code_hax",
        bench_log=log_lines.append,
    )

    handler(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="hello "),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="world"),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            SimpleNamespace(delta_content="thinking"),
        )
    )

    assert visible == []
    assert handler.state.response_buf == ["hello ", "world"]
    assert handler.state.reasoning_buf == ["thinking"]

    handler(
        _event(
            SDKSessionEventType.SUBAGENT_STARTED,
            SimpleNamespace(
                agent_name="rust-test-writer",
                tool_call_id="task_1",
                agent_id="agent_1",
            ),
        )
    )
    visible.clear()
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="subagent token", parent_tool_call_id="task_1"),
        )
    )
    handler(
        _event(
            SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            SimpleNamespace(delta_content="subagent thought", agent_id="agent_1"),
        )
    )

    assert visible == []
    assert handler.state.subagent_message_buffers["rust-test-writer"] == ["subagent token"]
    assert handler.state.subagent_reasoning_buffers["rust-test-writer"] == ["subagent thought"]

    handler(
        _event(
            SDKSessionEventType.ASSISTANT_TURN_END,
            SimpleNamespace(),
        )
    )
    rendered_log = "\n".join(log_lines)
    assert "Agent: hello world" in rendered_log
    assert "Thinking: thinking" in rendered_log


def test_stream_handler_message_renderers_use_markdown() -> None:
    handler = BenchmarkStreamHandler(
        bridge=_CollectingBridge(),
        step_mode="rust_code_hax",
        bench_log=lambda _line: None,
    )

    assistant = handler._render_assistant_content("```rust\nfn demo() {}\n```")
    assert isinstance(assistant, RichMarkdown)

    subagent = handler._render_subagent_message_content(
        "rust-test-writer",
        "```rust\nfn generated() {}\n```",
    )
    assert any(isinstance(renderable, RichMarkdown) for renderable in subagent.renderables)


def test_stream_handler_starts_live_output_for_all_tool_calls() -> None:
    bridge = _CollectingBridge()
    handler = BenchmarkStreamHandler(
        bridge=bridge,
        step_mode="rust_code_hax",
        bench_log=lambda _line: None,
    )

    handler(
        _event(
            SDKSessionEventType.TOOL_EXECUTION_START,
            SimpleNamespace(tool_name="cargo_test", tool_call_id="call_1", arguments={}),
        )
    )
    handler(
        _event(
            SDKSessionEventType.TOOL_EXECUTION_PARTIAL_RESULT,
            SimpleNamespace(tool_call_id="call_1", partial_output="unit line\nprop line"),
        )
    )

    assert bridge.tool_output_begins == ["cargo_test"]
    assert bridge.tool_output_lines == ["unit line", "prop line"]


def test_stream_handler_records_native_subagent_completion_as_pipeline_tool() -> None:
    class FakePipeline:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def record(
            self,
            tool_name: str,
            exit_code: int,
            stdout: str,
            stderr: str,
            duration_seconds: float | None = None,
        ) -> None:
            self.calls.append(
                {
                    "tool_name": tool_name,
                    "exit_code": exit_code,
                    "stdout": stdout,
                    "stderr": stderr,
                    "duration_seconds": duration_seconds,
                }
            )

    pipeline = FakePipeline()
    handler = BenchmarkStreamHandler(
        bridge=_CollectingBridge(),
        step_mode="rust_code_hax",
        bench_log=lambda _line: None,
        pipeline_state=pipeline,
    )

    handler(
        _event(
            SDKSessionEventType.SUBAGENT_COMPLETED,
            SimpleNamespace(
                agent_name="rust-property-test-writer",
                tool_call_id="task_2",
                duration_ms=1500,
            ),
        )
    )

    assert pipeline.calls == [
        {
            "tool_name": "subagent_write_rust_property_tests",
            "exit_code": 0,
            "stdout": "Subagent rust-property-test-writer completed",
            "stderr": "",
            "duration_seconds": 1.5,
        }
    ]


def test_stream_handler_notifies_bridge_after_pipeline_events() -> None:
    pipeline = SimpleNamespace()
    bridge = _CollectingBridge()
    handler = BenchmarkStreamHandler(
        bridge=bridge,
        step_mode="rust_code_hax",
        bench_log=lambda _line: None,
        pipeline_state=pipeline,
    )

    handler(
        _event(
            SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
            SimpleNamespace(
                tool_call_id="call_1",
                tool_name="cargo_build",
                result=SimpleNamespace(content='{"exit_code": 0}'),
            ),
        )
    )

    assert bridge.progress_calls == [pipeline]


@pytest.mark.asyncio
async def test_persist_benchmark_metrics_skips_coverage_when_requested(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    async def fail_collect(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("coverage collection should be skipped")

    class FakePipeline:
        log: list[Any] = []

        def summary(self) -> dict[str, Any]:
            return {"stages": []}

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.collect_llvm_cov_metrics",
        fail_collect,
    )
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)

    await persist_benchmark_metrics(
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        pipeline_state=FakePipeline(),
        collector=BenchmarkMetricsCollector(),
        model_id="test-model",
        reasoning_effort=None,
        task_definition_id="task",
        running_started_at=None,
        run_input_tokens_total=0,
        run_output_tokens_total=0,
        response_length=0,
        last_llm_turn_elapsed_seconds=0.0,
        skip_coverage_reason="skipped after session error",
    )

    metrics = json.loads((workspace / "results" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["coverage"]["coverage_error"] == "skipped after session error"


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


def test_session_trace_skips_streaming_deltas_and_logs_final_reasoning() -> None:
    message_delta = iter_benchmark_session_trace_lines(
        _event(
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            SimpleNamespace(delta_content="tok"),
        )
    )
    reasoning_delta = iter_benchmark_session_trace_lines(
        _event(
            SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            SimpleNamespace(delta_content="thought"),
        )
    )
    final_reasoning = iter_benchmark_session_trace_lines(
        _event(
            SDKSessionEventType.ASSISTANT_REASONING,
            SimpleNamespace(reasoning_text="combined thought sentence."),
        )
    )

    assert message_delta == []
    assert reasoning_delta == []
    assert len(final_reasoning) == 1
    assert "assistant.reasoning" in final_reasoning[0]
    assert "combined thought sentence." in final_reasoning[0]


class _DummyPipeline:
    def __init__(self) -> None:
        self.logger: Callable[[str], None] | None = None
        self.log: list[Any] = []

    def set_logger(self, logger: Callable[[str], None]) -> None:
        self.logger = logger

    def get_system_prompt(self) -> str:
        return "system"

    def get_user_prompt(self) -> str:
        return "user"


class _StubModelManager(ModelManager):
    def __init__(self, path: Path) -> None:
        self._logger = lambda _msg: None
        self.session_cfg: SessionConfiguration | None = None
        pipeline, handler, _, _ = build_mock_pipeline_handler_runtime_runner(path)
        self.pipeline: Any = pipeline
        self.permission_handler = handler

    def set_pipeline(self, pipeline: Any) -> None:
        self.pipeline = pipeline

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        return self.permission_handler  # type: ignore[return-value]

    def set_permission_logger(self, logger: Callable[[str], None]) -> None:
        self.permission_logger = logger

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        self.session_cfg = session_cfg
        raise RuntimeError("session stopped for test")

    def get_active_session(self) -> None:
        return None


@pytest.mark.parametrize(
    ("benchmark_name", "pipeline_type"),
    [
        ("rust_code_aeneas", PipelineType.RUST_CODE_AENEAS),
        ("natural_language_aeneas", PipelineType.NATURAL_LANGUAGE_AENEAS),
    ],
)
@pytest.mark.asyncio
async def test_run_benchmark_session_binds_pipeline_before_session_creation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    benchmark_name: str,
    pipeline_type: PipelineType,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    _make_lean_project(workspace / "proofs")
    pipeline: Any = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)
    task_configuration = _make_task_configuration(benchmark_name, pipeline_type)
    model_configuration = _make_model_configuration()

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )
    outcome = await run_benchmark_session(
        modelManager=model_manager,
        sdk=SDKClientKind.COPILOT_CLIENT,
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        reasoning="low",
        model_configuration=model_configuration,
        task_configuration=task_configuration,
        task_definition_id="addition",
        specialist_runner=_noop_specialist_runner,
        system_prompt="You are a helpful verification assistant.",
        tool_names=set(),
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
        pipeline_state=pipeline,
    )

    assert model_manager.pipeline is pipeline
    assert model_manager.session_cfg is not None
    assert model_manager.session_cfg.permission_handler is model_manager.permission_handler
    assert model_manager.session_cfg.get_config_directory() is None
    assert model_manager.session_cfg.get_mcp_servers() == aeneas_mcp_server(
        benchmark_name,
        str(workspace) + "/proofs",
    )
    assert outcome.session_error == "session stopped for test"


@pytest.mark.asyncio
async def test_run_benchmark_session_fails_when_lean_workspace_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    pipeline: Any = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)
    task_configuration = _make_task_configuration(
        "rust_code_aeneas",
        PipelineType.RUST_CODE_AENEAS,
    )
    model_configuration = _make_model_configuration()

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )

    outcome = await run_benchmark_session(
        modelManager=model_manager,
        sdk=SDKClientKind.COPILOT_CLIENT,
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        reasoning="low",
        model_configuration=model_configuration,
        task_configuration=task_configuration,
        task_definition_id="addition",
        specialist_runner=_noop_specialist_runner,
        system_prompt="You are a helpful verification assistant.",
        tool_names=set(),
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
    )

    assert outcome.session_error is not None
    assert outcome.session_error.startswith("Lean workspace failed to load:")
    assert model_manager.session_cfg is None


@pytest.mark.parametrize(
    ("benchmark_name", "pipeline_type"),
    [
        ("rust_code_hax", PipelineType.RUST_CODE_HAX),
        ("natural_language_hax", PipelineType.NATURAL_LANGUAGE_HAX),
    ],
)
@pytest.mark.asyncio
async def test_run_benchmark_session_omits_mcp_servers_for_non_aeneas_modes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    benchmark_name: str,
    pipeline_type: PipelineType,
) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    workspace = workspace_mgr.create("run_001", overwrite=True)
    pipeline: Any = _DummyPipeline()
    model_manager = _StubModelManager(tmp_path)
    task_configuration = _make_task_configuration(benchmark_name, pipeline_type)
    model_configuration = _make_model_configuration()

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_session.create_benchmark_tools",
        lambda *args, **kwargs: ([], pipeline),
    )
    outcome = await run_benchmark_session(
        modelManager=model_manager,
        sdk=SDKClientKind.COPILOT_CLIENT,
        workspace=workspace,
        workspace_mgr=workspace_mgr,
        reasoning="low",
        model_configuration=model_configuration,
        task_configuration=task_configuration,
        task_definition_id="addition",
        specialist_runner=_noop_specialist_runner,
        system_prompt="You are a helpful verification assistant.",
        on_tool_output=lambda _line: None,
        stream_bridge=HeadlessBenchmarkBridge(),
        running_started_at=None,
        bench_log_write=lambda _line: None,
        tool_names=set(),
        pipeline_state=pipeline,
    )

    assert model_manager.session_cfg is not None
    session_cfg = model_manager.session_cfg
    assert session_cfg.get_mcp_servers() == {}
    assert session_cfg.get_working_directory() == workspace
    assert session_cfg.default_agent_excluded_tools == DEFAULT_AGENT_EXCLUDED_TOOLS
    assert session_cfg.include_sub_agent_streaming_events is True
    assert len(session_cfg.subagent_configurations) == len(custom_agents_config())
    agents_by_name = {
        agent.client: agent.skills for agent in model_manager.session_cfg.subagent_configurations
    }
    assert agents_by_name == {
        "rust-test-writer": ["rust-test-writer"],
        "rust-property-test-writer": ["rust-property-test-writer"],
        "hax-annotator": ["hax-annotator"],
    }
    assert outcome.session_error == "session stopped for test"
