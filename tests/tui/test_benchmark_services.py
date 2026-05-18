# mypy: disable-error-code="arg-type"
from __future__ import annotations

import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from copilot import ModelCapabilitiesOverride, ModelLimitsOverride
from rich.console import Group
from rich.markdown import Markdown as RichMarkdown
from textual.widgets import Static

from src.benchmark.benchmark import LlvmCoverageMetrics
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.model_interface import SDKSessionEvent, SDKSessionEventType
from src.tui.benchmark.session_controller import BenchmarkSessionController
from src.tui.benchmark.services.benchmark_runner import run_benchmark
from src.tui.benchmark.services.metrics_service import persist_benchmark_result
from src.tui.benchmark.services.workspace_service import prepare_manual_benchmark
from src.tui.benchmark.state import PreparedBenchmark


class _DummyModelManager:
    def __init__(self, base_dir: Path) -> None:
        self._workspace_mgr = BenchmarkWorkspace(base_dir=base_dir)

    def create_workspace(
        self,
        name: str,
        input_type: str = "rust_code",
        verification_method: str = "aeneas",
        overwrite: bool = False,
    ) -> Path:
        return self._workspace_mgr.create(
            name,
            input_type=input_type,
            verification_method=verification_method,
            overwrite=overwrite,
        )


@pytest.mark.asyncio
async def test_persist_benchmark_result_writes_reasoning_effort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace_manager = BenchmarkWorkspace(base_dir=tmp_path / "workspaces")
    workspace = workspace_manager.create("reasoning-run", verification_method="hax")

    async def fake_coverage(*_args: Any, **_kwargs: Any) -> LlvmCoverageMetrics:
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=None,
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    monkeypatch.setattr(
        "src.tui.benchmark.services.metrics_service.collect_llvm_cov_metrics",
        fake_coverage,
    )

    await persist_benchmark_result(
        workspace=workspace,
        pipeline_state=None,
        workspace_manager=workspace_manager,
        bench_log=lambda _line: None,
        model_id="chatgpt-5.3-codex",
        running_started_at=None,
        metrics_collector=None,
        last_turn_elapsed_seconds=1.0,
        input_tokens_run=10,
        output_tokens_run=20,
        response_length=30,
        reasoning_effort="xhigh",
        pipeline_summary={"tests_passed_once": False, "stages": []},
        save_pipeline_log_state=None,
    )

    payload = json.loads((workspace / "results" / "metrics.json").read_text(encoding="utf-8"))
    assert payload["meta"]["model"] == "chatgpt-5.3-codex"
    assert payload["meta"]["reasoning_effort"] == "xhigh"


def test_prepare_manual_benchmark_copies_cargo_crate(tmp_path: Path) -> None:
    crate = tmp_path / "source-crate"
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text(
        (
            '[package]\nname = "source_crate"\nversion = "0.1.0"\nedition = "2021"\n'
            '\n[dev-dependencies]\nproptest = "0.1.0"\n'
        ),
        encoding="utf-8",
    )
    (crate / "src" / "lib.rs").write_text("pub fn answer() -> u32 { 42 }\n", encoding="utf-8")
    (crate / "config.yaml").write_text("crate_config: true\n", encoding="utf-8")

    manager = _DummyModelManager(tmp_path / "workspaces")
    prepared = prepare_manual_benchmark(
        model_manager=manager,
        name="crate-run",
        input_text=str(crate),
        mode="cargo_crate",
        verification_method="aeneas",
    )

    cargo_toml = (prepared.workspace / "Cargo.toml").read_text(encoding="utf-8")
    assert 'name = "source_crate"' in cargo_toml
    assert "[dev-dependencies]" in cargo_toml
    assert 'proptest = "1.11.0"' in cargo_toml
    assert 'cargo-llvm-cov = "0.8.5"' in cargo_toml
    assert (prepared.workspace / "src" / "lib.rs").read_text(encoding="utf-8") == (
        "pub fn answer() -> u32 { 42 }\n"
    )
    assert (prepared.workspace / "input.rs").read_text(encoding="utf-8") == str(crate)
    assert "crate-run" in (prepared.workspace / "config.yaml").read_text(encoding="utf-8")
    assert "crate_config" not in (prepared.workspace / "config.yaml").read_text(encoding="utf-8")


def test_prepare_manual_benchmark_rejects_non_crate_path(tmp_path: Path) -> None:
    manager = _DummyModelManager(tmp_path / "workspaces")

    with pytest.raises(ValueError, match="Cargo.toml"):
        prepare_manual_benchmark(
            model_manager=manager,
            name="bad-crate-run",
            input_text=str(tmp_path),
            mode="cargo_crate",
            verification_method="aeneas",
        )


@pytest.mark.asyncio
async def test_run_benchmark_passes_retry_count_to_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspaces" / "retry-run"
    workspace.mkdir(parents=True)
    captured: dict[str, Any] = {}

    class _Container:
        async def mount(self, _widget: Static) -> None:
            return None

    class _SessionController:
        def bench_log(self, _line: str) -> None:
            return None

        def scroll_output_container(self, _container: _Container) -> None:
            return None

    class _View:
        async def wait(self) -> None:
            return None

    class _Controller:
        def __init__(self, **_kwargs: Any) -> None:
            return None

        async def start_with_configuration(self, config: object) -> _View:
            captured["config"] = config
            return _View()

    def _prepare_manual_benchmark(**_kwargs: Any) -> PreparedBenchmark:
        return PreparedBenchmark(
            workspace=workspace,
            system_prompt="",
            user_prompt="",
            pipeline_mode="rust_code_aeneas",
            verification_method="aeneas",
            banner="benchmark",
        )

    def _build_configuration(**kwargs: Any) -> object:
        captured["max_retries"] = kwargs["max_retries"]
        return SimpleNamespace(
            models=SimpleNamespace(
                main_model=SimpleNamespace(
                    provider=object(),
                    model_name="deepseek-v4-pro:cloud",
                )
            )
        )

    capabilities = object()

    monkeypatch.setattr(
        "src.tui.benchmark.services.benchmark_runner.prepare_manual_benchmark",
        _prepare_manual_benchmark,
    )
    monkeypatch.setattr(
        "src.tui.benchmark.services.benchmark_runner.BenchmarkController",
        _Controller,
    )
    monkeypatch.setattr(
        "src.tui.benchmark.services.benchmark_runner.BenchmarkConfigurationFactory.build_configuration",
        _build_configuration,
    )
    monkeypatch.setattr(
        "src.tui.benchmark.services.benchmark_runner.discover_model_capabilities_for_provider",
        lambda *_args, **_kwargs: capabilities,
    )

    app = SimpleNamespace(
        state=SimpleNamespace(
            input_mode="rust_code",
            selected_verification_method="aeneas",
            selected_turn_type="sequential",
            provider_id="default",
            model_capabilities=None,
            max_retries=5,
            active_workspace=None,
        ),
        _modelManager=object(),
        _predefined_loader=object(),
        session_controller=_SessionController(),
        _container=None,
        _benchmark_controller=None,
        _benchmark_view=None,
    )

    await run_benchmark(
        app,
        name="retry-run",
        container=_Container(),
        text="pub fn f() {}",
    )

    assert captured["max_retries"] == 5
    assert app.state.model_capabilities is capabilities


def test_tui_subagent_deltas_are_logged_once_on_completion() -> None:
    bench_log = StringIO()
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=bench_log,
            progress_total_steps=0,
            progress_completed_steps=0,
        ),
        _container=None,
        _pipeline=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.SUBAGENT_STARTED,
            data=SimpleNamespace(
                agent_name="rust-test-writer",
                tool_call_id="task_1",
                agent_id="agent_1",
            ),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="hello ", parent_tool_call_id="task_1"),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="world", parent_tool_call_id="task_1"),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.SUBAGENT_COMPLETED,
            data=SimpleNamespace(
                agent_name="rust-test-writer",
                tool_call_id="task_1",
                agent_id="agent_1",
            ),
        )
    )

    log = bench_log.getvalue()
    assert "Subagent rust-test-writer: hello world" in log
    assert "Subagent rust-test-writer: hello \n" not in log
    assert "Subagent rust-test-writer: world\n" not in log


def test_tui_subagent_frames_are_keyed_by_instance() -> None:
    bench_log = StringIO()
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=bench_log,
            progress_total_steps=0,
            progress_completed_steps=0,
            streaming_widget=None,
            reasoning_widget=None,
        ),
        _container=None,
        _pipeline=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    for call_id, agent_id in (("task_1", "agent_1"), ("task_2", "agent_2")):
        controller.on_stream_event(
            SDKSessionEvent(
                type=SDKSessionEventType.SUBAGENT_STARTED,
                data=SimpleNamespace(
                    agent_name="rust-test-writer",
                    tool_call_id=call_id,
                    agent_id=agent_id,
                ),
            )
        )

    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="first", parent_tool_call_id="task_1"),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="second", parent_tool_call_id="task_2"),
        )
    )

    first_key = controller._stream_state.subagent_keys_by_call_id["task_1"]
    second_key = controller._stream_state.subagent_keys_by_call_id["task_2"]

    assert first_key != second_key
    assert controller._stream_state.subagent_message_buffers[first_key] == ["first"]
    assert controller._stream_state.subagent_message_buffers[second_key] == ["second"]
    assert len(controller._stream_state.subagent_log_widgets) == 2


def test_tui_subagent_frame_tracks_nested_tool_activity() -> None:
    bench_log = StringIO()
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=bench_log,
            progress_total_steps=0,
            progress_completed_steps=0,
            streaming_widget=None,
            reasoning_widget=None,
        ),
        _container=None,
        _pipeline=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.SUBAGENT_STARTED,
            data=SimpleNamespace(
                agent_name="rust-test-writer",
                tool_call_id="task_1",
            ),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_START,
            data=SimpleNamespace(
                tool_name="read_file",
                tool_call_id="tool_1",
                parent_tool_call_id="task_1",
                arguments={"path": "src/lib.rs"},
            ),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_PROGRESS,
            data=SimpleNamespace(
                tool_call_id="tool_1",
                progress_message="reading source",
            ),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
            data=SimpleNamespace(
                tool_call_id="tool_1",
                parent_tool_call_id="task_1",
                result=SimpleNamespace(content="pub fn f() {}"),
            ),
        )
    )

    key = controller._stream_state.subagent_keys_by_call_id["task_1"]
    activity = "\n".join(controller._stream_state.subagent_tool_buffers[key])

    assert "Reading" in activity
    assert "src/lib.rs" in activity
    assert "reading source" in activity
    assert "read_file" in activity
    assert "pub fn f()" in activity


def test_tui_reasoning_renderers_use_markdown() -> None:
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=StringIO(),
            progress_total_steps=0,
            progress_completed_steps=0,
            streaming_widget=None,
            reasoning_widget=None,
        ),
        _container=None,
        _pipeline=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    reasoning = controller.render_reasoning_content("Use **bold** and `code`.")
    assert any(isinstance(renderable, RichMarkdown) for renderable in reasoning.renderables)

    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.SUBAGENT_STARTED,
            data=SimpleNamespace(agent_name="rust-test-writer", tool_call_id="task_1"),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            data=SimpleNamespace(
                delta_content="Check **edge cases** with `dot`.",
                parent_tool_call_id="task_1",
            ),
        )
    )

    key = controller._stream_state.subagent_keys_by_call_id["task_1"]
    frame = controller._render_subagent_frame(key)
    assert any(isinstance(renderable, RichMarkdown) for renderable in frame.renderables)


def test_tui_message_renderers_use_markdown() -> None:
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=StringIO(),
            progress_total_steps=0,
            progress_completed_steps=0,
            streaming_widget=None,
            reasoning_widget=None,
        ),
        _container=None,
        _pipeline=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    message = controller.render_message_content("```rust\nfn demo() {}\n```", title="\nAgent:")
    assert isinstance(message, Group)
    assert any(isinstance(renderable, RichMarkdown) for renderable in message.renderables)

    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.SUBAGENT_STARTED,
            data=SimpleNamespace(agent_name="rust-test-writer", tool_call_id="task_1"),
        )
    )
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(
                delta_content="```rust\nfn generated() {}\n```",
                parent_tool_call_id="task_1",
            ),
        )
    )

    key = controller._stream_state.subagent_keys_by_call_id["task_1"]
    frame = controller._render_subagent_frame(key)
    assert any(isinstance(renderable, RichMarkdown) for renderable in frame.renderables)


def test_tui_live_output_frame_resets_for_each_tool_call() -> None:
    app = SimpleNamespace(
        state=SimpleNamespace(
            bench_log_file=StringIO(),
            live_output_widget=None,
            live_output_lines=[],
            live_output_title="",
        ),
        _container=None,
        call_later=lambda _callback: None,
    )
    controller = BenchmarkSessionController(app)

    controller.begin_tool_output("cargo_build")
    controller.on_tool_output("build line")
    build_render = str(app.state.live_output_widget.render())
    assert "cargo_build output" in build_render
    assert "build line" in build_render

    controller.begin_tool_output("cargo_test")
    controller.on_stream_event(
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_PARTIAL_RESULT,
            data=SimpleNamespace(partial_output="unit line\nprop line"),
        )
    )
    controller.flush_pending_ui_updates()

    test_render = str(app.state.live_output_widget.render())
    assert "cargo_test output" in test_render
    assert "unit line" in test_render
    assert "prop line" in test_render
    assert "build line" not in test_render


def test_tui_context_usage_prefers_discovered_model_capability_over_sdk_fallback() -> None:
    updates: list[tuple[int | None, int | None]] = []
    state = SimpleNamespace(
        bench_log_file=StringIO(),
        model_capabilities=ModelCapabilitiesOverride(
            limits=ModelLimitsOverride(max_context_window_tokens=1_048_576)
        ),
        session_context_token_limit=None,
        session_context_current_tokens=None,
        session_context_messages_length=None,
    )
    app = SimpleNamespace(
        state=state,
        _update_context_usage_label=lambda: updates.append(
            (state.session_context_current_tokens, state.session_context_token_limit)
        ),
    )
    controller = BenchmarkSessionController(app)

    controller._update_session_usage_info(
        {"current_tokens": 42_000, "context_token_limit": 128_000}
    )

    assert state.session_context_current_tokens == 42_000
    assert state.session_context_token_limit == 1_048_576
    assert updates == [(42_000, 1_048_576)]
