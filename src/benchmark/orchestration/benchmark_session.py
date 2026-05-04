"""Shared Copilot benchmark session: tools, streaming, and metrics persistence.

Used by the benchmark TUI and headless CLI repeats. UI differences are bridged via
:class:`BenchmarkSessionBridge`.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from rich.markup import escape
from textual.widgets import Static

from src.models.config.log import log_to_file as _log
from src.benchmark.benchmark import (
    BenchmarkMetricsCollector,
    build_metrics_payload,
    collect_llvm_cov_metrics,
)
from src.benchmark.lean_retry import (
    lean_build_success,
    load_run_metrics,
    retry_prompt_after_failed_lean,
)
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.benchmark.workspace import BenchmarkWorkspace
from src.benchmark.orchestration.benchmark_format import (
    LIVE_OUTPUT_TOOLS,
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
    SDKClientKind,
    SDKSession,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
    SubagentConfiguration,
    normalize_sdk_client_id,
)
from src.models.model_manager import ModelManager
from src.models.tools import create_benchmark_tools

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BENCHMARK_SKILLS_ROOT = _REPO_ROOT / ".github" / "skills"
_PERMISSION_TOOL_NAME_MAP: dict[str, str] = {
    "read": "read_file",
    "write": "write_file",
}
LEGACY_SUBAGENT_TOOL_NAMES: list[str] = [
    "subagent_generate_rust_tests",
    "subagent_write_rust_tests",
    "subagent_write_rust_property_tests",
    "subagent_add_hax_annotations",
]
DEFAULT_AGENT_EXCLUDED_TOOLS: list[str] = [
    "subagent_generate_rust_tests",
    "subagent_add_hax_annotations",
]
SUBAGENT_AGENT_TO_PIPELINE_TOOL: dict[str, str] = {
    "rust-test-writer": "subagent_write_rust_tests",
    "rust-property-test-writer": "subagent_write_rust_property_tests",
    "hax-annotator": "subagent_add_hax_annotations",
}
PIPELINE_TOOL_TO_SUBAGENT_AGENTS: dict[str, set[str]] = {
    "subagent_generate_rust_tests": {"rust-test-writer", "rust-property-test-writer"},
    "subagent_write_rust_tests": {"rust-test-writer"},
    "subagent_write_rust_property_tests": {"rust-property-test-writer"},
    "subagent_add_hax_annotations": {"hax-annotator"},
}


def benchmark_skill_directories(
    verification_method: str | None = None,
    skill_names: set[str] | None = None,
) -> list[str]:
    """Return SDK skill directories for the selected verification method."""
    if not _BENCHMARK_SKILLS_ROOT.is_dir():
        return []
    if skill_names is not None:
        directories: list[str] = []
        for skill_name in sorted(skill_names):
            candidates = [
                _BENCHMARK_SKILLS_ROOT / skill_name,
                _BENCHMARK_SKILLS_ROOT / (verification_method or "") / skill_name,
            ]
            for candidate in candidates:
                if candidate.is_dir():
                    directories.append(str(candidate))
                    break
        return directories
    if verification_method == "aeneas":
        aeneas_skills = _BENCHMARK_SKILLS_ROOT / "aeneas"
        directories = [str(_BENCHMARK_SKILLS_ROOT)]
        if aeneas_skills.is_dir():
            directories.append(str(aeneas_skills))
        return directories
    return [str(_BENCHMARK_SKILLS_ROOT)]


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


def session_idle_benchmark_turn_complete(event: Any) -> bool:
    """Return True if ``session.idle`` means the user prompt is fully finished.

    Some SDKs complete ``send_and_wait`` on the *first* ``session.idle``.
    For tool-heavy benchmarks, idle may be emitted while background agents or
    shells are still listed on the payload; treating that as completion ends the
    turn too early (metrics + disconnect while work continues). Only treat idle
    as completion when no background tasks are reported, or both lists are empty.
    """
    ev_type = getattr(event.type, "value", event.type)
    if ev_type != SDKSessionEventType.SESSION_IDLE.value:
        return False
    data = event.data
    bt = getattr(data, "background_tasks", None)
    if bt is None:
        return True
    agents = getattr(bt, "agents", None) or []
    shells = getattr(bt, "shells", None) or []
    return len(agents) == 0 and len(shells) == 0


async def send_prompt_and_wait_benchmark_turn(
    session: SDKSession,
    options: SDKSessionPayload,
    debug_log: Callable[[str], None] | None = None,
) -> Any:
    """Send a prompt and wait until ``session.idle`` indicates no background work.

    Uses the SDK-agnostic session interface but ignores intermediate idle events
    that still carry background agents or shells.

    *debug_log*: optional one-line sink (e.g. benchmark.log) for turn-wait diagnostics.
    """
    effective_timeout = options.get("timeout", 60.0)
    idle_event = asyncio.Event()
    error_event: Exception | None = None
    last_assistant_message: Any = None

    def _dl(msg: str) -> None:
        if debug_log:
            debug_log(msg)

    def handler(event: Any) -> None:
        nonlocal last_assistant_message, error_event
        if event.type == SDKSessionEventType.ASSISTANT_MESSAGE:
            last_assistant_message = event
        elif event.type == SDKSessionEventType.SESSION_IDLE:
            if session_idle_benchmark_turn_complete(event):
                _dl("[session] benchmark_turn: terminal session.idle — unblocking wait")
                idle_event.set()
            else:
                _dl(
                    "[session] benchmark_turn: non-terminal session.idle "
                    "(background work still reported; continuing to wait)"
                )
        elif event.type == SDKSessionEventType.SESSION_ERROR:
            err_msg = getattr(event.data, "message", str(event.data))
            _dl(f"[session] benchmark_turn: session.error in wait handler: {err_msg!r}")
            error_event = Exception(f"Session error: {err_msg}")
            idle_event.set()

    unsubscribe = session.on(handler)
    try:
        _dl(
            f"[session] benchmark_turn: begin wait for completing session.idle "
            f"(timeout={effective_timeout}s)"
        )
        await session.send(options)
        _dl("[session] benchmark_turn: session.send returned; waiting on idle signal…")
        await asyncio.wait_for(idle_event.wait(), timeout=effective_timeout)
        if error_event:
            raise error_event
        _dl("[session] benchmark_turn: wait finished successfully")
        return last_assistant_message
    except TimeoutError:
        _dl(
            f"[session] benchmark_turn: TIMEOUT after {effective_timeout}s "
            "— no completing session.idle (see earlier session.idle lines)"
        )
        raise TimeoutError(
            f"Timeout after {effective_timeout}s waiting for session.idle (benchmark turn complete)"
        ) from None
    finally:
        unsubscribe()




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

    def update_streaming_widget(self, widget: Any, full_markup: str) -> None:
        raise NotImplementedError

    def on_tool_output(self, line: str) -> None:
        """Forward subprocess tool output (preparation, bash tool, etc.) to the UI."""
        pass

    def on_pipeline_initialized(self, pipeline: Any) -> None:
        """Called once the pipeline is ready so the UI can display total stages."""
        pass


class HeadlessBenchmarkBridge(BenchmarkSessionBridge):
    """CLI: no Textual mounts; schedule coroutines on the running asyncio loop."""

    def __init__(
        self,
        on_pipeline_step: Callable[[int], None] | None = None,
        on_visible: Callable[[str], None] | None = None,
    ) -> None:
        self._on_pipeline_step = on_pipeline_step
        self._on_visible = on_visible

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

    def _start_assistant_stream_widget(self, full_markup: str) -> None:
        if self._is_headless():
            self.bridge.emit_user_visible(full_markup, "assistant-msg")
            return
        w = Static(full_markup, classes="assistant-msg")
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

    def _render_subagent_reasoning(self, name: str, content: str) -> str:
        return (
            f"[bold magenta]Subagent {escape(name)} thinking:[/bold magenta] "
            f"[dim]{escape(content)}[/dim]"
        )

    def _update_subagent_widget(
        self,
        widgets: dict[str, Any],
        name: str,
        full_markup: str,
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
            if self._is_headless():
                self.bridge.emit_user_visible(
                    self._render_subagent_reasoning(name, text),
                    "reasoning-msg",
                )
                self.bridge.scroll_output()
                return True
            self._update_subagent_widget(
                self.state.subagent_reasoning_widgets,
                name,
                self._render_subagent_reasoning(name, full),
                css_class="reasoning-msg",
            )
            self.bridge.scroll_output()
            return True
        self.state.subagent_message_buffers.setdefault(name, []).append(text)
        full = "".join(self.state.subagent_message_buffers[name])
        if self._is_headless():
            self.bridge.emit_user_visible(
                self._render_subagent_message(name, text),
                "assistant-msg",
            )
            self.bridge.scroll_output()
            return True
        self._update_subagent_widget(
            self.state.subagent_message_widgets,
            name,
            self._render_subagent_message(name, full),
            css_class="assistant-msg",
        )
        self.bridge.scroll_output()
        return True

    def __call__(self, event: Any) -> None:  # noqa: C901
        etype = event.type
        data = event.data

        if etype == SDKSessionEventType.ASSISTANT_USAGE:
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
                self.bench_log(f"Thinking: {''.join(self.state.reasoning_buf)}")
            if self.state.response_buf:
                self.bench_log(f"Agent: {''.join(self.state.response_buf)}")
            return

        if etype == SDKSessionEventType.ASSISTANT_REASONING_DELTA:
            if self._handle_subagent_delta(etype, data):
                return
            text = getattr(data, "delta_content", "") or getattr(data, "reasoning_text", "") or ""
            if text:
                self.state.reasoning_buf.append(text)
                full = "".join(self.state.reasoning_buf)
                markup = (
                    f"[bold magenta]Thinking:[/bold magenta] "
                    f"[dim]{escape(full)}[/dim]"
                )
                if self._is_headless():
                    self.bridge.emit_user_visible(
                        f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(text)}[/dim]",
                        "reasoning-msg",
                    )
                elif self.state.reasoning_widget is None:
                    w = Static(markup, classes="reasoning-msg")
                    self.state.reasoning_widget = w
                    self.bridge.mount_widget_async(w)
                else:
                    self.bridge.update_streaming_widget(self.state.reasoning_widget, markup)
                self.bridge.scroll_output()
            return

        if etype == SDKSessionEventType.ASSISTANT_REASONING:
            text = getattr(data, "reasoning_text", "") or ""
            if text and not self.state.reasoning_buf:
                self._mount_output(
                    f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(text)}[/dim]",
                    "reasoning-msg",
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

            if tool_name in LIVE_OUTPUT_TOOLS:
                self.state.live_output_lines = []
                self.state.live_output_widget = None
            return

        if etype == SDKSessionEventType.TOOL_EXECUTION_COMPLETE:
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

            if tool_name in LIVE_OUTPUT_TOOLS:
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
                self._mount_output(
                    f"[dim]⚙ {escape(tool_name)}: {escape(progress)}[/dim]",
                    "tool-msg",
                )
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
                self._start_assistant_stream_widget(full_markup)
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
                self._start_assistant_stream_widget(full_markup)
                return
            self.state.response_buf.append(delta)
            full = "".join(self.state.response_buf)
            full_markup = f"\n[bold green]Agent:[/bold green] {escape(full)}"
            if self._is_headless():
                self.bridge.emit_user_visible(escape(delta), "assistant-msg")
                self.bridge.scroll_output()
                return
            if self.state.streaming_widget:
                self.bridge.update_streaming_widget(self.state.streaming_widget, full_markup)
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


@dataclass
class BenchmarkSessionOutcome:
    session_error: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    llm_turn_seconds: float = 0.0
    response_text: str = ""
    pipeline_state: Any | None = None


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
) -> None:
    cfg = BenchmarkWorkspace.load_config(workspace)
    cov_t0 = time.monotonic()
    if bench_log:
        bench_log("[session] collect_llvm_cov_metrics starting …")

    def _cov_log(msg: str) -> None:
        if bench_log:
            bench_log(msg.rstrip("\n"))

    cov_info = await collect_llvm_cov_metrics(
        workspace,
        log_line=_cov_log if bench_log else None,
    )
    if bench_log:
        bench_log("[session] collect_llvm_cov_metrics finished …")
    collector.add_coverage_time(time.monotonic() - cov_t0)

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


async def run_copilot_benchmark_session(
    *,
    modelManager: ModelManager,
    sdk: str | SDKClientKind,
    workspace: Path,
    workspace_mgr: BenchmarkWorkspace,
    pipeline_mode: str,
    model_id: str,
    reasoning: Optional[str],
    task_definition_id: Optional[str],
    specialist_runner: Callable[[str, str], Any],
    on_tool_output: Callable[[str], None],
    stream_bridge: BenchmarkSessionBridge,
    running_started_at: Optional[float],
    bench_log_write: Callable[[str], None],
    provider_id: str = "copilot",
    provider_config: dict[str, Any] | None = None,
    model_capabilities: Any | None = None,
    send_timeout: float = 2400.0,
    lean_retry_max_turns: int = 1,
    on_lean_retry: Callable[[int, int], None] | None = None,
    tool_names: set[str] | None = None,
    use_native_custom_agents: bool = True,
    retry_prompt_factory: Callable[[Path, int, int], str] | None = None,
    pipeline_completion_predicate: Callable[[Any], bool] | None = None,
    pipeline_state: Any | None = None,
    turn_type: BenchmarkTurnType = BenchmarkTurnType.CONTINUOUS,
    user_prompt_override: str | None = None,
    enable_mcp_servers: bool = True,
    skill_names: set[str] | None = None,
    custom_agent_names: set[str] | None = None,
) -> BenchmarkSessionOutcome:
    """Run one SDK-backed tool session for a prepared workspace.

    When *lean_retry_max_turns* > 1, lean recovery reuses the **same** model
    session (follow-up user messages), matching the TUI. Each turn persists
    metrics so ``lean_build_success`` can be read from ``results/metrics.json``.
    """
    outcome = BenchmarkSessionOutcome()

    def _blog(text: str) -> None:
        bench_log_write(text + "\n")

    try:
        mcp_servers = (
            aeneas_mcp_server(pipeline_mode, workspace / "proofs") if enable_mcp_servers else {}
        )
    except ValueError as exc:
        outcome.session_error = f"Lean workspace failed to load: {exc}"
        _blog(f"Session error: {outcome.session_error}")
        return outcome

    metrics_collector = BenchmarkMetricsCollector()
    tools, pipeline = create_benchmark_tools(
        workspace,
        logger=modelManager._logger,
        on_output=on_tool_output,
        specialist_runner=specialist_runner,
        metrics=metrics_collector,
        pipeline_mode=pipeline_mode,
        tool_names=tool_names,
        pipeline_state=pipeline_state,
        turn_type=turn_type,
    )
    outcome.pipeline_state = pipeline
    pipeline.set_logger(_blog)
    modelManager.set_pipeline(pipeline)
    modelManager.set_permission_logger(_blog)

    system_prompt = pipeline.get_system_prompt()
    user_prompt = user_prompt_override or pipeline.get_user_prompt()

    session_cfg = SessionConfiguration(
        client=sdk,
        provider_id=provider_id,
        provider_config=provider_config,
        model_capabilities=model_capabilities,
        tools=tools,
        model=model_id,
        streaming=True,
        system_prompt=system_prompt,
        permission_handler=modelManager.get_permission_handler(),
        mcp_servers=mcp_servers,
        working_directory=workspace,
        subagent_configurations=(
            custom_agents_config(custom_agent_names) if use_native_custom_agents else []
        ),
        default_agent_excluded_tools=(
            DEFAULT_AGENT_EXCLUDED_TOOLS if use_native_custom_agents else []
        ),
        include_sub_agent_streaming_events=True,
    )
    session_cfg.set_config_directory(workspace / "agent")

    session_cfg.skill_directories = benchmark_skill_directories(
        "aeneas" if "aeneas" in pipeline_mode else "hax",
        skill_names=skill_names,
    )

    if reasoning:
        session_cfg.reasoning_effort = reasoning

    stream_handler = BenchmarkStreamHandler(
        bridge=stream_bridge,
        step_mode=pipeline_mode,
        bench_log=_blog,
        pipeline_state=pipeline,
    )

    session = None
    run_input_tokens_total = 0
    run_output_tokens_total = 0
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

    try:
        for attempt in range(1, lean_retry_max_turns + 1):
            if attempt > 1:
                stream_handler.reset_for_follow_up_turn()
                _blog(f"\n=== Benchmark agent turn {attempt}/{lean_retry_max_turns} ===\n")
                _blog(
                    "[session] [lean retry] same SDK session — "
                    "follow-up user message (recovery prompt).\n"
                )

            input_tokens = 0
            output_tokens = 0
            t_turn = time.monotonic()
            turn_error: Exception | None = None

            try:
                await send_prompt_and_wait_benchmark_turn(
                    session,
                    {"prompt": current_prompt, "timeout": send_timeout},
                    debug_log=_blog,
                )
            except Exception as exc:
                turn_error = exc
                outcome.session_error = str(exc)
                _blog(f"ERROR: {exc}")
                _log({"event": "benchmark_error", "error": str(exc)}, source="benchmark")

            turn_elapsed = time.monotonic() - t_turn
            run_input_tokens_total += input_tokens
            run_output_tokens_total += output_tokens

            outcome.llm_turn_seconds = turn_elapsed
            outcome.input_tokens = run_input_tokens_total
            outcome.output_tokens = run_output_tokens_total
            outcome.response_text = "".join(stream_handler.state.response_buf)

            _log(
                {
                    "event": "benchmark_session_done",
                    "workspace": str(workspace),
                    "model": model_id,
                    "response_length": len(outcome.response_text),
                    "input_tokens": run_input_tokens_total,
                    "output_tokens": run_output_tokens_total,
                    "elapsed_seconds": round(turn_elapsed, 3),
                    "benchmark_turn": attempt,
                    "benchmark_max_turns": lean_retry_max_turns,
                },
                source="benchmark",
            )

            _blog(
                "[session] LLM turn ended; persisting metrics (llvm-cov may run here) "
                "and pipeline_stages.json …"
            )
            await persist_benchmark_metrics(
                workspace=workspace,
                workspace_mgr=workspace_mgr,
                pipeline_state=pipeline,
                collector=metrics_collector,
                model_id=model_id,
                reasoning_effort=reasoning,
                task_definition_id=task_definition_id,
                running_started_at=running_started_at,
                run_input_tokens_total=run_input_tokens_total,
                run_output_tokens_total=run_output_tokens_total,
                response_length=len(outcome.response_text),
                last_llm_turn_elapsed_seconds=turn_elapsed,
                bench_log=_blog,
            )
            _blog("[session] Metrics and pipeline log write completed.")
            _blog(f"\n=== Agent turn finished: {turn_elapsed:.1f}s ===")

            if turn_error is not None:
                break

            metrics = load_run_metrics(workspace)
            pipeline_complete = (
                pipeline_completion_predicate(pipeline)
                if pipeline_completion_predicate is not None
                else True
            )
            if pipeline_complete and lean_build_success(metrics):
                break

            if attempt >= lean_retry_max_turns:
                break

            if on_lean_retry:
                on_lean_retry(attempt, lean_retry_max_turns)

            if retry_prompt_factory is not None:
                current_prompt = retry_prompt_factory(
                    workspace,
                    attempt + 1,
                    lean_retry_max_turns,
                )
            else:
                current_prompt = retry_prompt_after_failed_lean(
                    workspace,
                    attempt=attempt + 1,
                    max_attempts=lean_retry_max_turns,
                )
    finally:
        if session is not None:
            _blog("[session] stopping benchmark session …")
            try:
                await modelManager.stop_session()
            except Exception:
                pass
            _blog("[session] benchmark session stopped.")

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
                "Use the preloaded rust-test-writer skill and write tests/test_unit.rs."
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
                "Use the preloaded rust-property-test-writer skill and write tests/test_prop.rs."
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


def _specialist_system_prompt(agent_name: str) -> str:
    """Return the skill prompt for a direct specialist session."""
    from src.benchmark.instructions.skills import get_subagent_skill_instruction

    skill_name_by_agent = {
        "rust-test-writer": "subagent_write_rust_tests",
        "rust-property-test-writer": "subagent_write_rust_property_tests",
        "hax-annotator": "subagent_add_hax_annotations",
    }
    return get_subagent_skill_instruction(skill_name_by_agent.get(agent_name, agent_name))


def make_specialist_runner(
    client: str | SDKClientKind,
    model_manager: ModelManager,
    model_id: str,
    reasoning: Optional[str],
    provider_id: str = "copilot",
    provider_config: dict[str, Any] | None = None,
    model_capabilities: Any | None = None,
    bench_log: Callable[[str], None] | None = None,
    workspace: Path | None = None,
) -> Callable[[str, str], Any]:
    """Factory matching the benchmark TUI specialist-runner behavior.

    *bench_log*: optional sink for the same ``[session] …`` trace lines as the main
    benchmark (e.g. ``benchmark.log`` in CLI batch runs).
    """
    client_id = normalize_sdk_client_id(client)

    async def _run(agent_name: str, prompt: str) -> Dict[str, Any]:
        session_cfg = SessionConfiguration(
            client=client_id,
            provider_id=provider_id,
            provider_config=provider_config,
            model_capabilities=model_capabilities,
            model=model_id,
            streaming=True,
            permission_handler=model_manager.get_permission_handler(),
            system_prompt=_specialist_system_prompt(agent_name),
            working_directory=workspace,
            excluded_tools=["task"],
        )
        if workspace is not None:
            session_cfg.set_config_directory(workspace / "agent")
        if bench_log is not None:
            model_manager.set_permission_logger(bench_log)

        session_cfg.skill_directories = benchmark_skill_directories(
            "aeneas" if "aeneas" in agent_name else "hax"
        )
        if reasoning:
            session_cfg.reasoning_effort = reasoning

        response_parts: List[str] = []
        session = None
        client_handle = model_manager.get_client(client_id)
        try:
            session = await client_handle.create_session(session_cfg)
            if session is None:
                session = client_handle.get_session()
            if session is None:
                raise RuntimeError("Failed to create specialist session")
            if bench_log:
                bench_log(
                    "[session] specialist sub-session "
                    f"agent={agent_name!r} session_id={getattr(session, 'session_id', None)!r} "
                    f"workspace_path={getattr(session, 'workspace_path', None)!r}"
                )

            def _spec_log(line: str) -> None:
                if bench_log:
                    bench_log(line)
                _log({"event": "benchmark_specialist_trace", "line": line}, source="benchmark")

            def _on_event(event: Any) -> None:
                etype = event.type
                write_benchmark_session_trace(_spec_log, event)
                if etype == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA:
                    response_parts.append(getattr(event.data, "delta_content", "") or "")
                elif etype == SDKSessionEventType.ASSISTANT_MESSAGE and not response_parts:
                    response_parts.append(getattr(event.data, "content", "") or "")

            session.on(_on_event)
            await send_prompt_and_wait_benchmark_turn(
                session,
                {"prompt": prompt, "timeout": 600},
                debug_log=_spec_log,
            )
            return {"content": "".join(response_parts).strip()}
        except Exception as exc:
            return {"content": "", "error": str(exc)}
        finally:
            if session is not None:
                try:
                    await session.abort()
                except Exception:
                    pass

    return _run


def run_lean_lsp_mcp() -> int:
    """Run lean-lsp-mcp with benchmark workspace safety hooks installed."""
    from lean_lsp_mcp import main as lean_lsp_mcp_main

    install_lean_lsp_mcp_safety_hooks()
    return int(lean_lsp_mcp_main() or 0)


if __name__ == "__main__":
    sys.exit(run_lean_lsp_mcp())
