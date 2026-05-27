"""Shared Copilot benchmark session: tools, streaming, and metrics persistence.

Used by the benchmark TUI and headless CLI repeats. UI differences are bridged via
:class:`BenchmarkSessionBridge`.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional
from lean_lsp_mcp import main as lean_lsp_mcp_main

from rich.console import Group
from rich.markup import escape
from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual.widgets import Static

from src.benchmark.orchestration.specialist_runner import SpecialistRunner
from src.benchmark.pipeline import Pipeline, PipelineRecordOutcome
from src.models.config.config import ModelConfiguration
from src.models.config.log import log_to_file as _log
from src.benchmark.benchmark import (
    BenchmarkMetricsCollector,
    LlvmCoverageMetrics,
    build_metrics_payload,
    collect_llvm_cov_metrics,
)

from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType, TaskConfiguration
from src.benchmark.workspace import BenchmarkWorkspace
from src.benchmark.orchestration.benchmark_format import (
    PermissionDenial,
    _event_str_attr,
    format_permission_denial,
    format_tool_result,
    format_tool_start,
    parse_tool_args,
    permission_denial_from_completed_event_data,
    permission_denial_from_tool_completion_data,
    permission_request_info_from_event_data,
    record_native_subagent_event,
    strip_markup,
    subagent_agent_id_from_event_data,
    subagent_delta_text_from_event_data,
    subagent_name_from_event_data,
    subagent_tool_call_id_from_event_data,
    write_benchmark_session_trace,
)
from src.models.tooldefs.helpers import (
    LEAN_LSP_INVALIDATION_FILE,
    install_lean_lsp_mcp_safety_hooks,
    normalize_lean_project_path,
)
from src.models.model_interface import (
    MCPLocalServerConfig,
    SDKSessionEventType,
    SessionConfiguration,
    SubagentConfiguration,
)
from src.models.model_manager import ModelManager
from src.models.tools import create_benchmark_tools
from src.utils.client_id import SDKClientKind

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BENCHMARK_SKILLS_ROOT = _REPO_ROOT / ".github" / "skills"
LEGACY_SUBAGENT_TOOL_NAMES: list[str] = [
    "subagent_generate_rust_tests",
    "subagent_write_rust_tests",
    "subagent_write_rust_property_tests",
    "subagent_add_hax_annotations",
    "aeneas_init_subagent",
    "lean_evaluation",
]
DEFAULT_AGENT_EXCLUDED_TOOLS: list[str] = [
    "subagent_generate_rust_tests",
    "subagent_add_hax_annotations",
    "aeneas_init_subagent",
    "lean_evaluation",
]
SUBAGENT_AGENT_TO_PIPELINE_TOOL: dict[str, str] = {
    "rust-test-writer": "subagent_write_rust_tests",
    "rust-property-test-writer": "subagent_write_rust_property_tests",
    "hax-annotator": "subagent_add_hax_annotations",
    "aeneas-init": "aeneas_init_subagent",
    "lean-evaluation-unclosed-goals": "lean_evaluation",
    "lean-evaluation-proof-quality": "lean_evaluation",
}
PIPELINE_TOOL_TO_SUBAGENT_AGENTS: dict[str, set[str]] = {
    "subagent_generate_rust_tests": {"rust-test-writer", "rust-property-test-writer"},
    "subagent_write_rust_tests": {"rust-test-writer"},
    "subagent_write_rust_property_tests": {"rust-property-test-writer"},
    "subagent_add_hax_annotations": {"hax-annotator"},
    "aeneas_init_subagent": {"aeneas-init"},
    "lean_evaluation": {"lean-evaluation-unclosed-goals", "lean-evaluation-proof-quality"},
}


def session_idle_benchmark_turn_complete(event: Any, logger: Callable[[str], None] = lambda _msg: None) -> bool:
    """Return whether a session.idle event means no background work remains."""

    raw_type = getattr(event, "type", None)
    event_type = getattr(raw_type, "value", raw_type)
    if event_type != SDKSessionEventType.SESSION_IDLE.value:
        return False

    logger(f"Received session event: {getattr(event, 'type', None)}")
    data = getattr(event, "data", None)

    background_tasks = getattr(data, "background_tasks", None)
    if background_tasks is None:
        return True
    agents = getattr(background_tasks, "agents", None) or []
    shells = getattr(background_tasks, "shells", None) or []
    return len(agents) == 0 and len(shells) == 0

# claude did this form here
_MAX_DENIAL_CONTINUATIONS = 3


async def send_prompt_and_wait_benchmark_turn(
    session: Any,
    options: dict[str, Any],
    debug_log: Callable[[str], None] | None = None,
) -> Any | None:
    """Send a prompt and wait for a terminal session.idle event.

    When the pipeline permission handler denies a tool call mid-turn, the Copilot
    SDK ends the assistant turn and emits a no-background-task session.idle. If
    we treat that as terminal, the benchmark turn ends before the agent can react
    to the denial — so we collect denials during the turn and, on idle, re-prompt
    the agent with the denial feedback so it can pick an allowed tool.
    """

    effective_timeout = float(options.get("timeout", 60.0))
    idle_event = asyncio.Event()
    error_event: Exception | None = None

    request_tool_call_ids: dict[str, str] = {}
    request_tool_names: dict[str, str] = {}
    tool_names: dict[str, str] = {}
    pending_denials: list[PermissionDenial] = []
    seen_denial_ids: set[str] = set()
    progress_since_last_continuation = False

    def _log(message: str) -> None:
        if debug_log is not None:
            debug_log(message)

    def _record_denial(denial: PermissionDenial | None) -> None:
        if denial is None:
            return
        dedup_key = denial.tool_call_id or denial.request_id
        if dedup_key:
            if dedup_key in seen_denial_ids:
                return
            seen_denial_ids.add(dedup_key)
        pending_denials.append(denial)

    def _handler(event: Any) -> None:
        nonlocal error_event
        raw_type = getattr(event, "type", None)
        event_type = getattr(raw_type, "value", raw_type)
        if event_type == SDKSessionEventType.SESSION_ERROR.value:
            _log("[session] benchmark_turn: session error event received - unblocking wait with error")
            message = getattr(
                getattr(event, "data", None), "message", str(getattr(event, "data", ""))
            )
            error_event = RuntimeError(f"Session error: {message}")
            idle_event.set()
            return
        if event_type == SDKSessionEventType.PERMISSION_REQUESTED.value:
            info = permission_request_info_from_event_data(getattr(event, "data", None))
            if info.request_id and info.tool_call_id:
                request_tool_call_ids[info.request_id] = info.tool_call_id
            if info.request_id and info.tool_name:
                request_tool_names[info.request_id] = info.tool_name
            if info.tool_call_id and info.tool_name:
                tool_names.setdefault(info.tool_call_id, info.tool_name)
            return
        if event_type == SDKSessionEventType.PERMISSION_COMPLETED.value:
            _record_denial(
                permission_denial_from_completed_event_data(
                    getattr(event, "data", None),
                    request_tool_call_ids=request_tool_call_ids,
                    request_tool_names=request_tool_names,
                    tool_names=tool_names,
                )
            )
            return
        if event_type == SDKSessionEventType.TOOL_EXECUTION_COMPLETE.value:
            nonlocal progress_since_last_continuation
            data = getattr(event, "data", None)
            call_id = _event_str_attr(data, "tool_call_id")
            tool_name = (
                _event_str_attr(data, "tool_name")
                or tool_names.get(call_id, "")
                or "tool"
            )
            denial = permission_denial_from_tool_completion_data(
                data, tool_name=tool_name, tool_call_id=call_id
            )
            if denial is not None:
                _record_denial(denial)
            else:
                progress_since_last_continuation = True
            return
        if session_idle_benchmark_turn_complete(event, _log):
            _log("[session] benchmark_turn: terminal session.idle - unblocking wait")
            idle_event.set()
        elif event_type == SDKSessionEventType.SESSION_IDLE.value:
            _log("[session] benchmark_turn: non-terminal session.idle - continuing to wait")

    def _build_denial_continuation(denials: list[PermissionDenial]) -> str:
        lines = [
            "One or more of your previous tool calls were denied by the pipeline permission handler:",
        ]
        for denial in denials:
            tool = denial.tool_name or "tool"
            feedback = denial.feedback or denial.message or denial.kind or "denied"
            lines.append(f"- {tool}: {feedback}")
        lines.append(
            "Do not stop or summarise. Pick an allowed tool for the current pipeline stage "
            "(e.g. advance_to_next_task to move forward, or return_to_previous_task to fix a "
            "prerequisite) and continue the pipeline."
        )
        return "\n".join(lines)

    unsubscribe = session.on(_handler)
    denial_continuations = 0
    try:
        _log(f"[session] benchmark_turn: begin wait (timeout={effective_timeout}s)")
        await session.send(options)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + effective_timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError(
                    f"Timeout after {effective_timeout}s waiting for session.idle (benchmark turn complete)"
                )
            try:
                await asyncio.wait_for(idle_event.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                raise TimeoutError(
                    f"Timeout after {effective_timeout}s waiting for session.idle (benchmark turn complete)"
                ) from None

            if error_event is not None:
                raise error_event

            if not pending_denials:
                return None

            # Reset the consecutive-denial counter whenever the agent made
            # forward progress (any successful tool completion) since the last
            # re-prompt. The cap only triggers on consecutive denial-only loops.
            if progress_since_last_continuation:
                denial_continuations = 0
            progress_since_last_continuation = False

            if denial_continuations >= _MAX_DENIAL_CONTINUATIONS:
                _log(
                    f"[session] benchmark_turn: reached max ({_MAX_DENIAL_CONTINUATIONS}) "
                    "consecutive denial continuations - ending turn"
                )
                return None

            continuation_prompt = _build_denial_continuation(pending_denials)
            denial_count = len(pending_denials)
            pending_denials.clear()
            denial_continuations += 1
            idle_event.clear()
            _log(
                f"[session] benchmark_turn: re-prompting after {denial_count} denial(s) "
                f"(consecutive continuation {denial_continuations}/{_MAX_DENIAL_CONTINUATIONS})"
            )
            await session.send({"prompt": continuation_prompt, "timeout": effective_timeout})
    finally:
        unsubscribe()
# to here, claude

def benchmark_skill_directories(
        allowed_skills: set[str]
    ) -> list[str]:
    """Return a list of all benchmark skill directories."""

    
    if not _BENCHMARK_SKILLS_ROOT.is_dir():
        return []

    skill_directories: list[str] = []
    skill_groups = {p for p in _BENCHMARK_SKILLS_ROOT.iterdir() if p.is_dir()}
    for group in skill_groups:
        for skill_name in group.iterdir():
            if skill_name.is_dir() and skill_name.name in allowed_skills:
                skill_directories.append(str(_BENCHMARK_SKILLS_ROOT / group / skill_name))
    
    return skill_directories


def aeneas_mcp_server(
    pipeline_mode: str, lean_project_path: str | Path
) -> dict[str, MCPLocalServerConfig]:
    """Return Lean MCP tools for Aeneas benchmark sessions."""
    if "aeneas" not in pipeline_mode:
        return {}

    project_path = normalize_lean_project_path(lean_project_path)

    return {
        "lean-lsp": {
            "tools": [
                "lean_file_outline",
                "lean_diagnostic_messages",
                "lean_goal",
                "lean_term_goal",
                "lean_hover_info",
                "lean_declaration_file",
                "lean_references",
                "lean_completions",
                "lean_run_code",
                "lean_multi_attempt",
                "lean_get_widgets",
                "lean_get_widget_source",
                "lean_profile_proof",
                "lean_verify",
                "lean_local_search",
            ],
            "command": sys.executable,
            "args": [
                "-m",
                "src.benchmark.orchestration.benchmark_session",
                "--lean-project-path",
                str(project_path),
            ],
            "cwd": str(_REPO_ROOT),
            "env": {
                "LEAN_PROJECT_PATH": str(project_path),
                "LEAN_LSP_MCP_INVALIDATION_FILE": LEAN_LSP_INVALIDATION_FILE,
                "PYTHONPATH": os.pathsep.join(
                    part for part in [str(_REPO_ROOT), os.environ.get("PYTHONPATH", "")] if part
                ),
            },
        }
    }


# ---------------------------------------------------------------------------
# Stream state + bridge
# ---------------------------------------------------------------------------


@dataclass
class StreamHandlerState:
    tool_names: Dict[str, str] = field(default_factory=dict)
    pending_writes: Dict[str, str] = field(default_factory=dict)
    pending_edits: Dict[str, Dict[str, str]] = field(default_factory=dict)
    permission_request_tool_call_ids: Dict[str, str] = field(default_factory=dict)
    permission_request_tool_names: Dict[str, str] = field(default_factory=dict)
    denied_tool_calls: Dict[str, PermissionDenial] = field(default_factory=dict)
    displayed_permission_denials: set[str] = field(default_factory=set)
    streaming_widget: Any = None
    response_buf: List[str] = field(default_factory=list)
    got_first_token: bool = False
    reasoning_widget: Any = None
    reasoning_buf: List[str] = field(default_factory=list)
    live_output_widget: Any = None
    live_output_lines: List[str] = field(default_factory=list)
    step_index: int = 1
    subagent_names_by_call_id: Dict[str, str] = field(default_factory=dict)
    subagent_names_by_agent_id: Dict[str, str] = field(default_factory=dict)
    subagent_message_widgets: Dict[str, Any] = field(default_factory=dict)
    subagent_message_buffers: Dict[str, List[str]] = field(default_factory=dict)
    subagent_reasoning_widgets: Dict[str, Any] = field(default_factory=dict)
    subagent_reasoning_buffers: Dict[str, List[str]] = field(default_factory=dict)
    recorded_native_subagents: set[str] = field(default_factory=set)


class BenchmarkSessionBridge:
    """UI / logging bridge for :class:`BenchmarkStreamHandler`."""

    def schedule_coro(self, coro: Awaitable[Any]) -> None:
        raise NotImplementedError

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        """Show rich text in TUI or plain log in headless."""
        raise NotImplementedError

    def set_pipeline_step(self, step_index: int) -> None:
        """Optional progress (1-based index into BENCHMARK_PIPELINE_STEPS)."""
        raise NotImplementedError

    def scroll_output(self) -> None:
        raise NotImplementedError

    def get_output_container(self) -> Any:
        """Return the scroll container for benchmark output, or None."""
        raise NotImplementedError

    def mount_widget_async(self, widget: Any) -> None:
        """Schedule ``await container.mount(widget)`` when the UI has a container."""
        raise NotImplementedError

    def update_streaming_widget(self, widget: Any, full_markup: Any) -> None:
        raise NotImplementedError

    def on_tool_output(self, line: str) -> None:
        """Forward subprocess tool output (preparation, bash tool, etc.) to the UI."""
        pass

    def begin_tool_output(self, tool_name: str) -> None:
        """Start a fresh live output frame for a tool call."""
        del tool_name

    def background_output_handler(self, title: str) -> Callable[[str], None]:
        """Return an output handler for long-running background preparation."""
        del title
        return self.on_tool_output

    def subagent_output_handler(self, title: str) -> Callable[[str], None]:
        """Return an output handler for provider sub-session logs."""
        return self.background_output_handler(title)

    def on_pipeline_initialized(self, pipeline: Any) -> None:
        """Called once the pipeline is ready so the UI can display total stages."""
        pass

    def on_pipeline_progress_changed(self, pipeline: Any) -> None:
        """Called after a tool/subagent event may have advanced the pipeline."""
        del pipeline

    def on_turn_finished(self, outcome: "BenchmarkSessionOutcome") -> None:
        """Called when the LLM turn has ended, before post-turn metrics run."""
        del outcome

    def await_post_turn_metrics(self) -> bool:
        """Return whether session completion should wait for slow metrics."""
        return True

    def coverage_timeout_seconds(self) -> float | None:
        """Optional coverage timeout override for this bridge."""
        return None

    def stop_session_on_turn_end(self) -> bool:
        """Return whether the SDK session should be stopped after the turn."""
        return True

    def on_stream_event(self, event: Any) -> None:
        """Optional hook to handle raw session events (e.g., usage info)."""
        pass

    def show_stream_deltas(self) -> bool:
        """Return whether headless views should print live assistant token deltas."""
        return True


class HeadlessBenchmarkBridge(BenchmarkSessionBridge):
    """CLI: no Textual mounts; schedule coroutines on the running asyncio loop."""

    def __init__(
        self,
        on_pipeline_step: Callable[[int], None] | None = None,
        on_visible: Callable[[str], None] | None = None,
        *,
        show_stream_deltas: bool = True,
    ) -> None:
        self._on_pipeline_step = on_pipeline_step
        self._on_visible = on_visible
        self._show_stream_deltas = show_stream_deltas

    def schedule_coro(self, coro: Awaitable[Any]) -> None:
        try:
            asyncio.ensure_future(coro)
        except RuntimeError:
            return

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        """Plain log is handled by :meth:`BenchmarkStreamHandler._mount_output`."""
        del css_class
        if self._on_visible is not None:
            self._on_visible(strip_markup(rich_markup))

    def set_pipeline_step(self, step_index: int) -> None:
        if self._on_pipeline_step is not None:
            self._on_pipeline_step(step_index)

    def scroll_output(self) -> None:
        pass

    def get_output_container(self) -> Any:
        return None

    def mount_widget_async(self, widget: Any) -> None:
        pass

    def update_streaming_widget(self, widget: Any, full_markup: str) -> None:
        pass

    def on_stream_event(self, event: Any) -> None:
        pass

    def show_stream_deltas(self) -> bool:
        return self._show_stream_deltas

    def on_pipeline_progress_changed(self, pipeline: Any) -> None:
        if self._on_pipeline_step is None:
            return
        total = int(getattr(pipeline, "get_total_steps", lambda: 0)() or 0)
        active_step = int(getattr(pipeline, "get_current_step_index", lambda: 0)() or 0)
        stage_name = getattr(pipeline, "current_stage_name", lambda: "")()
        display_step = total if stage_name == "completed" else active_step + 1
        self._on_pipeline_step(max(0, min(display_step, total)))

    def subagent_output_handler(self, title: str) -> Callable[[str], None]:
        def _handle(rich_markup: str) -> None:
            if self._on_visible is None:
                return
            text = strip_markup(rich_markup).strip()
            if text:
                self._on_visible(f"{title}: {text}")

        return _handle


class BenchmarkStreamHandler:
    """Handle Copilot session stream events (shared TUI / CLI)."""

    def __init__(
        self,
        *,
        bridge: BenchmarkSessionBridge,
        step_mode: str,
        bench_log: Callable[[str], None],
        pipeline_state: Any | None = None,
    ) -> None:
        self.bridge = bridge
        self.step_mode = step_mode
        self.bench_log = bench_log
        self.pipeline_state = pipeline_state
        self.state = StreamHandlerState()

    def reset_for_follow_up_turn(self) -> None:
        """Clear assistant stream state before a second user message on the same session."""
        self.state.response_buf = []
        self.state.got_first_token = False
        self.state.reasoning_buf = []
        self.state.reasoning_widget = None
        self.state.streaming_widget = None
        self.state.subagent_message_widgets.clear()
        self.state.subagent_message_buffers.clear()
        self.state.subagent_reasoning_widgets.clear()
        self.state.subagent_reasoning_buffers.clear()

    def _mount_output(self, content: str, css_class: str = "tool-msg") -> None:
        self.bench_log(content)
        self.bridge.emit_user_visible(content, css_class)

    def _is_headless(self) -> bool:
        return self.bridge.get_output_container() is None

    @staticmethod
    def _render_reasoning_content(content: str, *, title: str = "\nThinking:") -> Group:
        return Group(
            Text(title, style="bold magenta"),
            RichMarkdown(content, style="dim"),
        )

    @staticmethod
    def _render_assistant_content(content: str) -> RichMarkdown:
        return RichMarkdown(f"\n**Agent:**\n{content}")

    def _discard_pending_tool_preview(self, call_id: str) -> None:
        if not call_id:
            return
        self.state.pending_writes.pop(call_id, None)
        self.state.pending_edits.pop(call_id, None)

    def _show_permission_denial(self, denial: PermissionDenial) -> None:
        call_id = denial.tool_call_id
        if call_id:
            self.state.denied_tool_calls[call_id] = denial
            self._discard_pending_tool_preview(call_id)
            if call_id in self.state.displayed_permission_denials:
                return
            self.state.displayed_permission_denials.add(call_id)
        tool_name = denial.tool_name or self.state.tool_names.get(call_id, "tool")
        self._mount_output(format_permission_denial(tool_name, denial), "error-msg")

    def _notify_pipeline_progress(self) -> None:
        if self.pipeline_state is not None:
            self.bridge.on_pipeline_progress_changed(self.pipeline_state)

    def _start_assistant_stream_widget(self, full_markup: str, content: str = "") -> None:
        if self._is_headless():
            if self.bridge.show_stream_deltas():
                self.bridge.emit_user_visible(full_markup, "assistant-msg")
            return
        w = Static(self._render_assistant_content(content), classes="assistant-msg")
        self.state.streaming_widget = w
        self.bridge.mount_widget_async(w)

    def _remember_subagent(self, data: Any) -> str:
        name = subagent_name_from_event_data(data)
        call_id = subagent_tool_call_id_from_event_data(data)
        agent_id = subagent_agent_id_from_event_data(data)
        if not name:
            name = agent_id or call_id
        if name and call_id:
            self.state.subagent_names_by_call_id[call_id] = name
        if name and agent_id:
            self.state.subagent_names_by_agent_id[agent_id] = name
        return name

    def _subagent_name_for_delta(self, data: Any) -> str:
        direct_name = subagent_name_from_event_data(data)
        if direct_name:
            return direct_name
        agent_id = subagent_agent_id_from_event_data(data)
        if agent_id and agent_id in self.state.subagent_names_by_agent_id:
            return self.state.subagent_names_by_agent_id[agent_id]
        call_id = subagent_tool_call_id_from_event_data(data)
        if call_id and call_id in self.state.subagent_names_by_call_id:
            return self.state.subagent_names_by_call_id[call_id]
        if agent_id:
            return agent_id
        if call_id:
            return call_id
        return ""

    def _render_subagent_message(self, name: str, content: str) -> str:
        return f"\n[bold blue]Subagent {escape(name)}:[/bold blue] {escape(content)}"

    def _render_subagent_message_content(self, name: str, content: str) -> Group:
        return Group(
            Text(f"Subagent {name}:", style="bold blue"),
            RichMarkdown(content),
        )

    def _render_subagent_reasoning(self, name: str, content: str) -> str:
        return (
            f"[bold magenta]Subagent {escape(name)} thinking:[/bold magenta] "
            f"[dim]{escape(content)}[/dim]"
        )

    def _render_subagent_reasoning_content(self, name: str, content: str) -> Group:
        return self._render_reasoning_content(
            content,
            title=f"Subagent {name} thinking:",
        )

    def _update_subagent_widget(
        self,
        widgets: dict[str, Any],
        name: str,
        full_markup: Any,
        *,
        css_class: str,
    ) -> None:
        widget = widgets.get(name)
        if widget is None:
            widget = Static(full_markup, classes=css_class)
            widgets[name] = widget
            self.bridge.mount_widget_async(widget)
            return
        self.bridge.update_streaming_widget(widget, full_markup)

    def _handle_subagent_delta(self, event_type: SDKSessionEventType, data: Any) -> bool:
        name = self._subagent_name_for_delta(data)
        if not name:
            return False
        text = subagent_delta_text_from_event_data(data)
        if not text:
            return True
        if event_type == SDKSessionEventType.ASSISTANT_REASONING_DELTA:
            self.state.subagent_reasoning_buffers.setdefault(name, []).append(text)
            full = "".join(self.state.subagent_reasoning_buffers[name])
            self.bench_log(f"Subagent {name} thinking: {text}")
            if self._is_headless():
                if self.bridge.show_stream_deltas():
                    self.bridge.emit_user_visible(
                        self._render_subagent_reasoning(name, text),
                        "reasoning-msg",
                    )
                self.bridge.scroll_output()
                return True
            self._update_subagent_widget(
                self.state.subagent_reasoning_widgets,
                name,
                self._render_subagent_reasoning_content(name, full),
                css_class="reasoning-msg",
            )
            self.bridge.scroll_output()
            return True
        self.state.subagent_message_buffers.setdefault(name, []).append(text)
        full = "".join(self.state.subagent_message_buffers[name])
        self.bench_log(f"Subagent {name}: {text}")
        if self._is_headless():
            if self.bridge.show_stream_deltas():
                self.bridge.emit_user_visible(
                    self._render_subagent_message(name, text),
                    "assistant-msg",
                )
            self.bridge.scroll_output()
            return True
        self._update_subagent_widget(
            self.state.subagent_message_widgets,
            name,
            self._render_subagent_message_content(name, full),
            css_class="assistant-msg",
        )
        self.bridge.scroll_output()
        return True

    def __call__(self, event: Any) -> None:  # noqa: C901
        etype = event.type
        data = event.data

        if etype == SDKSessionEventType.ASSISTANT_USAGE:
            return

        if etype in (
            SDKSessionEventType.SESSION_USAGE_INFO,
            SDKSessionEventType.SESSION_CONTEXT_CHANGED,
            SDKSessionEventType.SESSION_INFO,
        ):
            self.bridge.on_stream_event(event)
            return

        if etype == SDKSessionEventType.ASSISTANT_TURN_START:
            self.state.streaming_widget = None
            self.state.response_buf = []
            self.state.got_first_token = False
            self.state.reasoning_widget = None
            self.state.reasoning_buf = []
            self.state.subagent_message_widgets.clear()
            self.state.subagent_message_buffers.clear()
            self.state.subagent_reasoning_widgets.clear()
            self.state.subagent_reasoning_buffers.clear()
            return

        if etype == SDKSessionEventType.ASSISTANT_TURN_END:
            if self.state.reasoning_buf:
                self.bench_log(f"\nThinking: {''.join(self.state.reasoning_buf)}")
            if self.state.response_buf:
                self.bench_log(f"\nAgent: {''.join(self.state.response_buf)}")
            return

        if etype == SDKSessionEventType.ASSISTANT_REASONING_DELTA:
            if self._handle_subagent_delta(etype, data):
                return
            text = getattr(data, "delta_content", "") or getattr(data, "reasoning_text", "") or ""
            if text:
                self.state.reasoning_buf.append(text)
                full = "".join(self.state.reasoning_buf)
                if self._is_headless():
                    if self.bridge.show_stream_deltas():
                        self.bridge.emit_user_visible(
                            f"\n[bold magenta]Thinking:[/bold magenta] [dim]{escape(text)}[/dim]",
                            "reasoning-msg",
                        )
                elif self.state.reasoning_widget is None:
                    w = Static(self._render_reasoning_content(full), classes="reasoning-msg")
                    self.state.reasoning_widget = w
                    self.bridge.mount_widget_async(w)
                else:
                    self.bridge.update_streaming_widget(
                        self.state.reasoning_widget,
                        self._render_reasoning_content(full),
                    )
                self.bridge.scroll_output()
            return

        if etype == SDKSessionEventType.ASSISTANT_REASONING:
            text = getattr(data, "reasoning_text", "") or ""
            if text and not self.state.reasoning_buf:
                self.bench_log(f"\nThinking: {text}")
                if self._is_headless():
                    self.bridge.emit_user_visible(
                        f"\n[bold magenta]Thinking:[/bold magenta] [dim]{escape(text)}[/dim]",
                        "reasoning-msg",
                    )
                else:
                    self.bridge.mount_widget_async(
                        Static(self._render_reasoning_content(text), classes="reasoning-msg")
                    )
            return

        if etype == SDKSessionEventType.TOOL_EXECUTION_START:
            tool_name = getattr(data, "tool_name", "?") or "?"
            call_id = getattr(data, "tool_call_id", None)
            if call_id:
                self.state.tool_names[call_id] = tool_name
            args = getattr(data, "arguments", None)

            if tool_name == "report_intent":
                args_dict = parse_tool_args(args)
                intent = args_dict.get("intent", "")
                if intent:
                    self._mount_output(f"\n[bold]{escape(intent)}[/bold]", "meta-msg")
                return

            if tool_name == "write_file":
                args_dict = parse_tool_args(args)
                content = args_dict.get("content", "")
                if call_id and content:
                    self.state.pending_writes[call_id] = content

            if tool_name == "edit":
                args_dict = parse_tool_args(args)
                if call_id:
                    self.state.pending_edits[call_id] = {
                        "old_str": args_dict.get("old_str", ""),
                        "new_str": args_dict.get("new_str", ""),
                    }

            label = format_tool_start(tool_name, args)
            self._mount_output(label, "tool-msg")
            self.state.live_output_lines = []
            self.state.live_output_widget = None
            self.bridge.begin_tool_output(tool_name)
            return

        if etype == SDKSessionEventType.TOOL_EXECUTION_COMPLETE:
            self._notify_pipeline_progress()
            call_id = getattr(data, "tool_call_id", None)
            tool_name = getattr(data, "tool_name", None)
            if not tool_name and call_id:
                tool_name = self.state.tool_names.get(call_id)
            tool_name = tool_name or "tool"

            if call_id:
                denial = self.state.denied_tool_calls.pop(call_id, None)
                if denial is not None:
                    self._discard_pending_tool_preview(call_id)
                    self.state.displayed_permission_denials.discard(call_id)
                    return

            completion_denial = permission_denial_from_tool_completion_data(
                data,
                tool_name=tool_name,
                tool_call_id=call_id or "",
            )
            if completion_denial is not None:
                self._show_permission_denial(completion_denial)
                return

            if tool_name in ("report_intent", "sql"):
                return
            if tool_name == "read_file":
                return

            self.state.live_output_widget = None

            result = getattr(data, "result", None)
            result_text = ""
            if result:
                content = getattr(result, "content", None)
                if content:
                    result_text = str(content)

            written_content = ""
            if tool_name == "write_file" and call_id:
                written_content = self.state.pending_writes.pop(call_id, "")

            edit_info: dict[str, str] = {}
            if tool_name == "edit" and call_id:
                edit_info = self.state.pending_edits.pop(call_id, {})

            label = format_tool_result(
                tool_name,
                result_text,
                written_content=written_content,
                edit_info=edit_info,
            )
            self._mount_output(label, "tool-result-msg")
            return

        if etype == SDKSessionEventType.PERMISSION_REQUESTED:
            info = permission_request_info_from_event_data(data)
            if info.request_id and info.tool_call_id:
                self.state.permission_request_tool_call_ids[info.request_id] = info.tool_call_id
            if info.request_id and info.tool_name:
                self.state.permission_request_tool_names[info.request_id] = info.tool_name
            if info.tool_call_id and info.tool_name:
                self.state.tool_names.setdefault(info.tool_call_id, info.tool_name)
            return

        if etype == SDKSessionEventType.PERMISSION_COMPLETED:
            denial = permission_denial_from_completed_event_data(
                data,
                request_tool_call_ids=self.state.permission_request_tool_call_ids,
                request_tool_names=self.state.permission_request_tool_names,
                tool_names=self.state.tool_names,
            )
            if denial is not None:
                self._show_permission_denial(denial)
            request_id = _event_str_attr(data, "request_id")
            if request_id:
                self.state.permission_request_tool_call_ids.pop(request_id, None)
                self.state.permission_request_tool_names.pop(request_id, None)
            return

        if etype == SDKSessionEventType.TOOL_EXECUTION_PROGRESS:
            tool_name = getattr(data, "tool_name", "?") or "?"
            progress = getattr(data, "progress_message", "") or ""
            if progress:
                self.bridge.on_tool_output(f"{tool_name}: {progress}")
                self.bridge.scroll_output()
            return

        if etype == SDKSessionEventType.TOOL_EXECUTION_PARTIAL_RESULT:
            partial = getattr(data, "partial_output", "") or ""
            if partial:
                for line in str(partial).splitlines() or [str(partial)]:
                    self.bridge.on_tool_output(line)
                self.bridge.scroll_output()
            return

        if etype == SDKSessionEventType.SESSION_ERROR:
            msg = getattr(data, "message", "") or "Unknown error"
            err_type = getattr(data, "error_type", "") or ""
            label = f"[bold red]✘ Error:[/bold red] {escape(msg)}"
            if err_type:
                label += f" [dim]({escape(err_type)})[/dim]"
            self._mount_output(label, "error-msg")
            return

        if etype == SDKSessionEventType.SESSION_WARNING:
            msg = getattr(data, "message", "") or str(data)
            self._mount_output(
                f"[bold yellow]⚠ Warning:[/bold yellow] {escape(msg)}",
                "session-msg",
            )
            return

        if etype == SDKSessionEventType.SESSION_INFO:
            msg = getattr(data, "message", "") or str(data)
            self._mount_output(f"[dim]ℹ {escape(msg)}[/dim]", "session-msg")
            return

        if etype == SDKSessionEventType.SESSION_COMPACTION_START:
            self._mount_output("[dim]⟳ Context compaction starting…[/dim]", "meta-msg")
            return

        if etype == SDKSessionEventType.SESSION_COMPACTION_COMPLETE:
            pre = getattr(data, "pre_compaction_tokens", "?")
            post = getattr(data, "post_compaction_tokens", "?")
            self._mount_output(
                f"[dim]⟳ Context compacted: {pre} → {post} tokens[/dim]",
                "meta-msg",
            )
            return

        if etype == SDKSessionEventType.ASSISTANT_MESSAGE:
            content = getattr(data, "content", "") or ""
            if content and not self.state.response_buf:
                self.state.got_first_token = True
                self.state.response_buf = [content]
                full_markup = f"\n[bold green]Agent:[/bold green] {escape(content)}"
                self._start_assistant_stream_widget(full_markup, content)
            return

        if etype == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA:
            if self._handle_subagent_delta(etype, data):
                return
            delta = getattr(data, "delta_content", "") or ""
            if not delta:
                return
            if not self.state.got_first_token:
                self.state.got_first_token = True
                self.state.response_buf = [delta]
                full_markup = f"\n[bold green]Agent:[/bold green] {escape(delta)}"
                self._start_assistant_stream_widget(full_markup, delta)
                return
            self.state.response_buf.append(delta)
            full = "".join(self.state.response_buf)
            full_markup = f"\n[bold green]Agent:[/bold green] {escape(full)}"
            if self._is_headless():
                if self.bridge.show_stream_deltas():
                    self.bridge.emit_user_visible(escape(delta), "assistant-msg")
                self.bridge.scroll_output()
                return
            if self.state.streaming_widget:
                self.bridge.update_streaming_widget(
                    self.state.streaming_widget,
                    self._render_assistant_content(full),
                )
            self.bridge.scroll_output()
            return

        if etype == SDKSessionEventType.ASSISTANT_INTENT:
            return

        if etype == SDKSessionEventType.SUBAGENT_STARTED:
            name = self._remember_subagent(data) or "?"
            self._mount_output(
                f"[bold blue]▸ Subagent started:[/bold blue] {escape(str(name))}",
                "session-msg",
            )
            return

        if etype == SDKSessionEventType.SUBAGENT_COMPLETED:
            name = self._remember_subagent(data) or "?"
            record_native_subagent_event(
                self.pipeline_state,
                etype,
                data,
                recorded_keys=self.state.recorded_native_subagents,
            )
            self._notify_pipeline_progress()
            full_msg = "".join(self.state.subagent_message_buffers.get(name, []))
            if full_msg:
                self.bench_log(f"Subagent {name}: {full_msg}")
            full_thinking = "".join(self.state.subagent_reasoning_buffers.get(name, []))
            if full_thinking:
                self.bench_log(f"Subagent {name} thinking: {full_thinking}")
            self._mount_output(
                f"[bold blue]▸ Subagent completed:[/bold blue] {escape(str(name))}",
                "session-msg",
            )
            return

        if etype == SDKSessionEventType.SUBAGENT_FAILED:
            name = self._remember_subagent(data) or "?"
            record_native_subagent_event(
                self.pipeline_state,
                etype,
                data,
                recorded_keys=self.state.recorded_native_subagents,
            )
            self._notify_pipeline_progress()
            full_msg = "".join(self.state.subagent_message_buffers.get(name, []))
            if full_msg:
                self.bench_log(f"Subagent {name}: {full_msg}")
            self._mount_output(
                f"[bold red]▸ Subagent failed:[/bold red] {escape(str(name))}",
                "error-msg",
            )
            return


# ---------------------------------------------------------------------------
# Session outcome + run
# ---------------------------------------------------------------------------



class BenchmarkSessionOutcome:
    pipeline_record: list[PipelineRecordOutcome]
    response_text: Optional[str] = None
    session_error: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    llm_turn_elapsed_seconds: float = 0.0
    pipeline_state: Optional[Pipeline] = None
    
    def __init__(
            self,
            pipeline_record: list[PipelineRecordOutcome],
            response_text: Optional[str] = None,
            session_error: Optional[str] = None,
            input_tokens: int = 0,
            output_tokens: int = 0,
            llm_turn_elapsed_seconds: float = 0.0,
            pipeline_state: Optional[Pipeline] = None,
    ):
        self.pipeline_record = pipeline_record
        self.response_text = response_text
        self.session_error = session_error
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.llm_turn_elapsed_seconds = llm_turn_elapsed_seconds
        self.pipeline_state = pipeline_state

    def save_as_json(self, path: Path) -> None:
        with path.open("w", encoding="utf-8") as f:
            json.dump(
                {
                    "pipeline_record": [record.to_dict() for record in self.pipeline_record],
                    "response_text": self.response_text,
                    "session_error": self.session_error,
                    "input_tokens": self.input_tokens,
                    "output_tokens": self.output_tokens,
                    "llm_turn_elapsed_seconds": self.llm_turn_elapsed_seconds,
                },
                f,
                indent=2,
            )

    @classmethod
    def load_from_json(cls, path: Path) -> "BenchmarkSessionOutcome":
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            pipeline_record = [PipelineRecordOutcome.from_dict(record) for record in data.get("pipeline_record", [])]
            return cls(
                pipeline_record=pipeline_record,
                response_text=data.get("response_text"),
                session_error=data.get("session_error"),
                input_tokens=data.get("input_tokens", 0),
                output_tokens=data.get("output_tokens", 0),
                llm_turn_elapsed_seconds=data.get("llm_turn_elapsed_seconds", 0.0),
            )
    


def skipped_coverage_info(reason: str) -> LlvmCoverageMetrics:
    return LlvmCoverageMetrics(
        coverage_tool="cargo-llvm-cov",
        coverage_error=reason,
        coverage=None,
        coverage_line_pct=None,
        coverage_region_pct=None,
    )


async def persist_benchmark_metrics(
    *,
    workspace: Path,
    workspace_mgr: BenchmarkWorkspace,
    pipeline_state: Any,
    collector: BenchmarkMetricsCollector,
    model_id: str,
    reasoning_effort: Optional[str],
    task_definition_id: Optional[str],
    running_started_at: Optional[float],
    run_input_tokens_total: int,
    run_output_tokens_total: int,
    response_length: int,
    last_llm_turn_elapsed_seconds: float,
    bench_log: Callable[[str], None] | None = None,
    skip_coverage_reason: str | None = None,
    coverage_timeout_seconds: float | None = None,
) -> None:
    cfg = BenchmarkWorkspace.load_config(workspace)
    cov_t0 = time.monotonic()

    def _cov_log(msg: str) -> None:
        if bench_log:
            bench_log(msg.rstrip("\n"))

    if skip_coverage_reason is not None:
        cov_info = skipped_coverage_info(skip_coverage_reason)
        if bench_log:
            bench_log(f"[session] collect_llvm_cov_metrics skipped: {skip_coverage_reason}")
    else:
        if bench_log:
            timeout_label = (
                f", timeout={coverage_timeout_seconds:g}s"
                if coverage_timeout_seconds is not None
                else ""
            )
            bench_log(f"[session] collect_llvm_cov_metrics starting{timeout_label} …")
        cov_info = await collect_llvm_cov_metrics(
            workspace,
            timeout_seconds=coverage_timeout_seconds,
            log_line=_cov_log if bench_log else None,
        )
        coverage_elapsed = time.monotonic() - cov_t0
        if bench_log:
            bench_log(
                "[session] collect_llvm_cov_metrics finished "
                f"in {coverage_elapsed:.1f}s …"
            )
        collector.add_coverage_time(coverage_elapsed)

    wall: Optional[float] = None
    if running_started_at is not None:
        wall = time.monotonic() - running_started_at

    payload = build_metrics_payload(
        workspace=workspace,
        benchmark_name=cfg.name,
        input_type=cfg.input_type,
        model=model_id,
        reasoning_effort=reasoning_effort,
        task_definition_id=task_definition_id,
        pipeline_summary=pipeline_state.summary(),
        collector=collector,
        elapsed_seconds_total=wall,
        elapsed_seconds_llm_turn=float(last_llm_turn_elapsed_seconds),
        input_tokens_run=run_input_tokens_total,
        output_tokens_run=run_output_tokens_total,
        response_length=response_length,
        coverage_info=cov_info,
    )
    if cfg.save_metrics:
        workspace_mgr.save_result(workspace, payload)
    workspace_mgr.save_pipeline_log(workspace, pipeline_state)


async def run_benchmark_session(
    modelManager: ModelManager,
    sdk: SDKClientKind,
    workspace: Path,
    workspace_mgr: BenchmarkWorkspace,
    reasoning: Optional[str],
    model_configuration: ModelConfiguration,
    task_configuration: TaskConfiguration,
    task_definition_id: Optional[str],
    specialist_runner: SpecialistRunner,
    tool_names: set[str],
    system_prompt: str,
    on_tool_output: Callable[[str], None],
    stream_bridge: BenchmarkSessionBridge,
    running_started_at: Optional[float],
    bench_log_write: Callable[[str], None],
    model_capabilities: Any | None = None,
    skill_directories: Optional[list[str]] = None,
    send_timeout: float = 2400.0,
    on_lean_retry: Callable[[int, int], None] | None = None,
    use_native_custom_agents: bool = True,
    retry_prompt_factory: Callable[[Path, int, int], str] | None = None,
    pipeline_state: Optional[Pipeline] = None,
    turn_type: BenchmarkTurnType = BenchmarkTurnType.CONTINUOUS,
    user_prompt_override: str | None = None,
    enable_mcp_servers: bool = True,
    skill_names: set[str] | None = None,
    custom_agent_names: set[str] | None = None,
) -> BenchmarkSessionOutcome:
    """Run one agent session."""

    outcome = BenchmarkSessionOutcome(
        pipeline_record=[],
    )

    task_name = task_configuration.benchmark_name
    task_type = task_configuration.task_type.value

    def _blog(text: str) -> None:
        bench_log_write(text + "\n")

    try:
        mcp_servers = aeneas_mcp_server(task_type, workspace / "proofs")
    except ValueError as exc:
        outcome.session_error = f"Lean workspace failed to load: {exc}"
        _blog(f"Session error: {outcome.session_error}")
        return outcome

    if pipeline_state is None:
        raise RuntimeError("Pipeline not passed into run_benchmark_session")

    pipeline_mode = task_configuration.task_type.value
    tools, pipeline = create_benchmark_tools(
        workspace,
        logger=modelManager.get_benchmark_logger(),
        on_output=on_tool_output,
        specialist_runner=specialist_runner,
        pipeline_mode=pipeline_mode,
        tool_names=tool_names,
        pipeline=pipeline_state,
    )
    outcome.pipeline_record += pipeline.log
    pipeline.set_logger(_blog)
    modelManager.set_pipeline(pipeline)
    modelManager.set_permission_logger(_blog)

    user_prompt = pipeline.get_user_prompt()

    provider_config = model_configuration.provider
    provider_id = provider_config.provider_id

    session_cfg = SessionConfiguration(
        client=sdk,
        provider_id=provider_id,
        provider_config=provider_config,
        model_capabilities=model_capabilities,
        skill_directories=skill_directories or [],
        tools=tools,
        model=model_configuration.model_name,
        streaming=True,
        system_prompt=system_prompt,
        permission_handler=modelManager.get_permission_handler(),
        mcp_servers=mcp_servers,
        working_directory=workspace,
        available_tools=list(tool_names),
        subagent_configurations=(
            custom_agents_config(custom_agent_names) if use_native_custom_agents else []
        ),
        default_agent_excluded_tools=(
            DEFAULT_AGENT_EXCLUDED_TOOLS if use_native_custom_agents else []
        ),
        include_sub_agent_streaming_events=True,
    )

    if skill_names is not None:
        session_cfg.skills = list(skill_names)

    if reasoning:
        session_cfg.reasoning_effort = reasoning

    stream_handler = BenchmarkStreamHandler(
        bridge=stream_bridge,
        step_mode=task_name,
        bench_log=_blog,
        pipeline_state=pipeline,
    )

    session = None
    run_input_tokens_total = 0
    run_output_tokens_total = 0

    if user_prompt_override is not None:
        current_prompt = user_prompt_override
    else:
        current_prompt = user_prompt

    try:
        await modelManager.create_session(session_cfg)
        session = modelManager.get_active_session()
        if session is None:
            raise RuntimeError("Failed to create session")
    except Exception as exc:
        outcome.session_error = str(exc)
        _blog(f"Session error: {exc}")
        return outcome

    sid = getattr(session, "session_id", None)
    wpath = getattr(session, "workspace_path", None)
    _blog(f"[session] created session_id={sid!r} workspace_path={wpath!r}")

    input_tokens = 0
    output_tokens = 0

    def _on_usage(event: Any) -> None:
        nonlocal input_tokens, output_tokens
        if event.type == SDKSessionEventType.ASSISTANT_USAGE:
            data = event.data
            input_tokens += int(getattr(data, "input_tokens", 0))
            output_tokens += int(getattr(data, "output_tokens", 0))

    def _on_event(event: Any) -> None:
        stream_handler(event)
        _on_usage(event)
        write_benchmark_session_trace(_blog, event)

    session.on(_on_event)

    input_tokens = 0
    output_tokens = 0
    t_turn = time.monotonic()

    try:
        await send_prompt_and_wait_benchmark_turn(
            session,
            {"prompt": current_prompt, "timeout": send_timeout},
            debug_log=_blog,
        )
    except Exception as exc:
        outcome.session_error = str(exc)
        _blog(f"ERROR: {exc}")
        _log({"event": "benchmark_error", "error": str(exc)}, source="benchmark")

    turn_elapsed = time.monotonic() - t_turn
    run_input_tokens_total += input_tokens
    run_output_tokens_total += output_tokens

    outcome.input_tokens = run_input_tokens_total
    outcome.output_tokens = run_output_tokens_total
    outcome.llm_turn_elapsed_seconds = turn_elapsed

    outcome.response_text = "".join(stream_handler.state.response_buf)

    _log(
        {
            "event": "benchmark_session_done",
            "workspace": str(workspace),
            "model": model_configuration.model_name,
            "response_length": len(outcome.response_text),
            "input_tokens": run_input_tokens_total,
            "output_tokens": run_output_tokens_total,
            "elapsed_seconds": round(turn_elapsed, 3),
        },
        source="benchmark",
    )

    _blog(
        "[session] LLM turn ended; persisting metrics (llvm-cov may run here) "
        "and pipeline_stages.json …"
    )
    stream_bridge.on_pipeline_progress_changed(pipeline)
    stream_bridge.on_turn_finished(outcome)

    if outcome.session_error and session is not None:
        _blog("[session] stopping benchmark session after turn error …")
        try:
            await modelManager.stop_session()
        except Exception as exc:
            _blog(f"[session] benchmark session stop after error failed: {exc}")
        else:
            _blog("[session] benchmark session stopped after turn error.")
        session = None


    return outcome


"""
    client: str = ""
    model: str = ""
    streaming: bool = False
    system_prompt: str = ""
    user_prompt: str = ""
    tools: list = []
    permission_handler: ToolRequestHandler | None = None
    reasoning_effort: str = ""
    skill_directories: list[Path] = []
"""


def custom_agents_config(agent_names: set[str] | None = None) -> List[SubagentConfiguration]:
    """Shared custom-agent definitions for main and specialist Copilot sessions."""
    agents = [
        SubagentConfiguration(
            client="rust-test-writer",
            streaming=True,
            tools=["read_file", "write_file", "list_files", "cargo_test"],
            user_prompt=(
                "Write deterministic Rust unit tests for the benchmark crate. "
                "Use the preloaded rust-test-writer skill and write tests/test_unit.rs. "
                "Inspect the whole src/ tree, not only src/lib.rs. "
                "Use relative paths such as src/lib.rs, Cargo.toml, and tests/test_unit.rs; "
                "do not pass absolute workspace paths or escape spaces in paths."
            ),
            skills=["rust-test-writer"],
            description="Writes deterministic Rust unit tests for the benchmark crate.",
        ),
        SubagentConfiguration(
            client="rust-property-test-writer",
            streaming=True,
            tools=["read_file", "write_file", "list_files", "cargo_test"],
            user_prompt=(
                "Write property-based Rust tests for the benchmark crate. "
                "Use the preloaded rust-property-test-writer skill and write tests/test_prop.rs. "
                "Inspect the whole src/ tree, not only src/lib.rs. "
                "Use relative paths such as src/lib.rs, Cargo.toml, and tests/test_prop.rs; "
                "do not pass absolute workspace paths or escape spaces in paths."
            ),
            skills=["rust-property-test-writer"],
            description="Writes property-based Rust tests for the benchmark crate.",
        ),
        SubagentConfiguration(
            client="hax-annotator",
            streaming=True,
            tools=["read_file", "write_file", "cargo_build", "cargo_hax_into_lean"],
            user_prompt=(
                "Add hax annotations to src/lib.rs and document them in specs/hax_annotations.txt. "
                "Use the preloaded hax-annotator skill."
            ),
            skills=["hax-annotator"],
            description="Adds hax contracts and annotation notes for the benchmark crate.",
        ),
    ]
    if agent_names is None:
        return agents
    return [agent for agent in agents if agent.client in agent_names]


def run_lean_lsp_mcp() -> int:
    """Run lean-lsp-mcp with benchmark workspace safety hooks installed."""

    install_lean_lsp_mcp_safety_hooks()
    return int(lean_lsp_mcp_main() or 0)


if __name__ == "__main__":
    sys.exit(run_lean_lsp_mcp())
