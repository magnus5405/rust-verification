"""Session controller for the benchmark TUI."""

# mypy: ignore-errors

from __future__ import annotations

import asyncio
import copy
import json
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, cast

from rich.console import Group
from rich.markup import escape
from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual.timer import Timer
from textual.widgets import ProgressBar, Static
from textual.worker import WorkerCancelled

from src.models.config.log import log_to_file as _log
from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.benchmark import BenchmarkMetricsCollector
from src.benchmark.orchestration.benchmark_format import (
    format_permission_denial,
    format_tool_result,
    format_tool_start,
    parse_tool_args,
    permission_denial_from_completed_event_data,
    permission_denial_from_tool_completion_data,
    permission_request_info_from_event_data,
    record_native_subagent_event,
    subagent_agent_id_from_event_data,
    subagent_delta_text_from_event_data,
    subagent_name_from_event_data,
    subagent_tool_call_id_from_event_data,
    write_benchmark_session_trace,
)
from src.benchmark.orchestration.benchmark_session import (
    DEFAULT_AGENT_EXCLUDED_TOOLS,
    aeneas_mcp_server,
    benchmark_skill_directories,
    custom_agents_config,
    send_prompt_and_wait_benchmark_turn,
    BenchmarkSessionBridge,
)
from src.benchmark.log_display_filter import should_hide_benchmark_log_line_from_display
from src.models.model_capabilities import context_window_tokens_from_payload
from src.models.model_interface import SDKSession, SDKSessionEventType, SessionConfiguration
from src.models.tooldefs.helpers import run_cmd
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.tools import create_benchmark_tools
from src.tui.benchmark.pipeline_progress_ui import pipeline_header_progress
from src.tui.benchmark.services.metrics_service import persist_benchmark_result
from src.tui.benchmark.services.stream_event_adapter import StreamEventState
from src.tui.benchmark.widgets.session_messages import assistant_message, session_message

_MAX_BENCHMARK_TURNS = 1


def _load_run_metrics(workspace: Path) -> dict[str, Any] | None:
    metrics_path = workspace / "results" / "metrics.json"
    try:
        payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _lean_build_success(metrics: dict[str, Any]) -> bool:
    lean = metrics.get("lean")
    if not isinstance(lean, dict):
        return False
    return bool(
        lean.get("lean_build_success")
        or lean.get("lean_build_success_achieved")
        or lean.get("lean_valid")
    )


class BenchmarkSessionController(BenchmarkSessionBridge):
    """Owns benchmark session lifecycle, streaming adaptation, and persistence."""

    UI_UPDATE_INTERVAL_SECONDS = 0.08

    def __init__(self, app: "BenchmarkApp") -> None:
        self.app = app
        self._stream_state = StreamEventState()
        self._persist_lock = asyncio.Lock()
        self._pending_widget_updates: dict[Static, tuple[Any | Callable[[], Any], bool]] = {}
        self._pending_output_scroll = False
        self._ui_flush_scheduled = False
        self._ui_flush_timer: Timer | None = None

    @staticmethod
    def strip_markup(text: str) -> str:
        return re.sub(r"(?<!#)\[/?[A-Za-z0-9_# -]+\]", "", text)

    def bench_log(self, text: str) -> None:
        handle = self.app.state.bench_log_file
        if handle is None or handle.closed:
            return
        try:
            handle.write(self.strip_markup(text) + "\n")
            handle.flush()
        except Exception:
            return

    @staticmethod
    def render_assistant_markdown(content: str) -> str:
        return f"\n**Agent:**\n{content}"

    @staticmethod
    def render_assistant_content(content: str) -> RichMarkdown:
        return RichMarkdown(BenchmarkSessionController.render_assistant_markdown(content))

    @staticmethod
    def render_message_content(content: str, *, title: str | None = None) -> Group | RichMarkdown:
        if title:
            return Group(
                Text(title, style="bold"),
                RichMarkdown(content),
            )
        return RichMarkdown(content)

    @staticmethod
    def render_reasoning_content(content: str, *, title: str = "\nThinking:") -> Group:
        return Group(
            Text(title, style="bold magenta"),
            RichMarkdown(content, style="dim"),
        )

    @staticmethod
    def _format_command_output(output: dict[str, Any]) -> str:
        parts: list[str] = []
        stdout = str(output.get("stdout") or "").strip()
        stderr = str(output.get("stderr") or "").strip()
        if stdout:
            parts.append(f"stdout:\n{stdout}")
        if stderr:
            parts.append(f"stderr:\n{stderr}")
        return "\n\n".join(parts) if parts else "(no output captured)"

    def mount_output(self, content: str, css_class: str = "tool-msg") -> None:
        self.bench_log(content)
        self.mount_widget(session_message(content, css_class))

    def _discard_pending_tool_preview(self, call_id: str) -> None:
        if not call_id:
            return
        self._stream_state.pending_writes.pop(call_id, None)
        self._stream_state.pending_edits.pop(call_id, None)

    def _show_permission_denial(self, denial: Any) -> None:
        call_id = denial.tool_call_id
        if call_id:
            self._stream_state.denied_tool_calls[call_id] = denial
            self._discard_pending_tool_preview(call_id)
            if call_id in self._stream_state.displayed_permission_denials:
                return
            self._stream_state.displayed_permission_denials.add(call_id)
        tool_name = denial.tool_name or self._stream_state.tool_names.get(call_id, "tool")
        self.mount_output(format_permission_denial(tool_name, denial), "error-msg")

    def mount_widget(self, widget: Static, *, before: Static | None = None) -> None:
        container = getattr(self.app, "_container", None)
        if not container:
            return

        async def _do_mount() -> None:
            before_is_attached = before is not None and bool(getattr(before, "is_attached", False))
            if before_is_attached:
                await container.mount(widget, before=before)
            else:
                await container.mount(widget)
            self._scroll_output_container(container)

        self.app.call_later(_do_mount)

    def schedule_coro(self, coro: Awaitable[Any]) -> None:
        def _schedule() -> None:
            asyncio.ensure_future(coro)

        self.app.call_later(_schedule)

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        self.mount_output(rich_markup, css_class)

    def set_pipeline_step(self, step_index: int) -> None:
        self.app.state.step_index = step_index
        self._set_progress_completed_steps()

    def on_pipeline_initialized(self, pipeline: Any) -> None:
        self.app._pipeline = pipeline
        self._set_progress_completed_steps()

    def on_pipeline_progress_changed(self, pipeline: Any) -> None:
        self.app._pipeline = pipeline
        self._set_progress_completed_steps()

    def on_turn_finished(self, outcome: Any) -> None:
        self.bench_log("[session] turn finished; clearing TUI busy state before metrics.")
        self.app.state.last_turn_session_error = getattr(outcome, "session_error", None)

        def _clear_busy() -> None:
            self.app.state.busy = False
            try:
                self.app._update_run_button_state()
            except Exception:
                return

        self.app.call_later(_clear_busy)

    def await_post_turn_metrics(self) -> bool:
        return False

    def coverage_timeout_seconds(self) -> float | None:
        return None

    def stop_session_on_turn_end(self) -> bool:
        return False

    def get_output_container(self) -> Any:
        return getattr(self.app, "_container", None)

    def mount_widget_async(self, widget: Any) -> None:
        if isinstance(widget, Static):
            self.mount_widget(widget)

    def update_streaming_widget(self, widget: Any, full_markup: Any) -> None:
        if isinstance(widget, Static):
            self.update_widget(widget, full_markup)

    def _arm_pending_ui_flush(self) -> None:
        if not self._pending_widget_updates:
            self._ui_flush_scheduled = False
            return
        self._ui_flush_timer = self.app.set_timer(
            self.UI_UPDATE_INTERVAL_SECONDS,
            self.flush_pending_ui_updates,
            name="benchmark-stream-ui-flush",
        )

    def queue_widget_update(
        self,
        widget: Static,
        content: Any | Callable[[], Any],
        *,
        layout: bool = True,
        scroll: bool = True,
    ) -> None:
        self._pending_widget_updates[widget] = (content, layout)
        self._pending_output_scroll = self._pending_output_scroll or scroll
        if self._ui_flush_scheduled:
            return
        self._ui_flush_scheduled = True
        self.app.call_later(self._arm_pending_ui_flush)

    def flush_pending_ui_updates(self) -> None:
        if self._ui_flush_timer is not None:
            self._ui_flush_timer.stop()
            self._ui_flush_timer = None
        self._ui_flush_scheduled = False
        updates = self._pending_widget_updates
        should_scroll = self._pending_output_scroll
        self._pending_widget_updates = {}
        self._pending_output_scroll = False
        for widget, (content, layout) in updates.items():
            rendered = content() if callable(content) else content
            widget.update(rendered, layout=layout)
        if should_scroll:
            self.scroll_output()

    def update_widget(
        self,
        widget: Static,
        content: Any | Callable[[], Any],
        *,
        layout: bool = True,
        scroll: bool = True,
    ) -> None:
        self.queue_widget_update(widget, content, layout=layout, scroll=scroll)

    def scroll_output(self) -> None:
        try:
            container = self.app.query_one("#output-container")
            self._scroll_output_container(container)
        except Exception:
            return

    def _scroll_output_container(self, container: Any) -> None:
        try:
            scroll_if_needed = getattr(container, "scroll_end_if_needed", None)
            if callable(scroll_if_needed):
                scroll_if_needed()
            else:
                container.scroll_end(animate=False)
        except Exception:
            return

    def scroll_output_container(self, container: Any) -> None:
        self._scroll_output_container(container)

    def on_tool_output(self, line: str) -> None:
        self.bench_log(line)
        if should_hide_benchmark_log_line_from_display(line):
            return

        self.app.state.live_output_lines.append(line)
        output_lines = self.app.state.live_output_lines

        def _live_output_markup() -> str:
            display_lines = output_lines[-50:]
            prefix = ""
            if len(output_lines) > 50:
                prefix = f"... ({len(output_lines) - 50} lines above)\n"
            text = prefix + "\n".join(display_lines)
            title = getattr(self.app.state, "live_output_title", "") or "Tool output"
            return f"[bold]{escape(title)}[/bold]\n[dim]{escape(text)}[/dim]"

        if self.app.state.live_output_widget is not None:
            widget = self.app.state.live_output_widget
            self.update_widget(widget, _live_output_markup)
            return

        self.app.state.live_output_widget = Static(_live_output_markup(), classes="tool-result-msg")
        self.mount_widget(self.app.state.live_output_widget)

    def begin_tool_output(self, tool_name: str) -> None:
        self.app.state.live_output_title = f"{tool_name} output" if tool_name else "Tool output"
        self.app.state.live_output_lines = []
        self.app.state.live_output_widget = None

    def background_output_handler(self, title: str) -> Callable[[str], None]:
        output_lines: list[str] = []

        def _markup() -> str:
            display_lines = output_lines[-50:]
            prefix = ""
            if len(output_lines) > 50:
                prefix = f"... ({len(output_lines) - 50} lines above)\n"
            text = prefix + "\n".join(display_lines)
            if text:
                return f"[bold]{escape(title)}[/bold]\n[dim]{escape(text)}[/dim]"
            return f"[bold]{escape(title)}[/bold]"

        widget = Static(_markup(), classes="tool-result-msg")
        self.mount_widget(widget)

        def _handle(line: str) -> None:
            self.bench_log(line)
            if should_hide_benchmark_log_line_from_display(line):
                return
            output_lines.append(line)
            self.update_widget(widget, _markup, scroll=False)

        return _handle

    def subagent_output_handler(self, title: str) -> Callable[[str], None]:
        output_blocks: list[tuple[str | None, Any]] = []
        block_indexes: dict[str, int] = {}

        def _render_block(rich_markup: str) -> Any:
            thinking_prefix = "\n[bold magenta]Thinking:[/bold magenta] [dim]"
            if rich_markup.startswith(thinking_prefix):
                body = rich_markup.removeprefix(thinking_prefix)
                if body.endswith("[/dim]"):
                    body = body[: -len("[/dim]")]
                return self.render_reasoning_content(body)
            agent_prefix = "[bold green]Agent:[/bold green]\n"
            if rich_markup.startswith(agent_prefix):
                body = rich_markup.removeprefix(agent_prefix)
                return self.render_message_content(body, title="\nAgent:")
            return Text.from_markup(rich_markup)

        def _markup() -> Group:
            display_blocks = [block for _, block in output_blocks[-50:]]
            renderables: list[Any] = [Text(title, style="bold blue")]
            if len(output_blocks) > 50:
                renderables.append(
                    Text(f"... ({len(output_blocks) - 50} entries above)", style="dim")
                )
            renderables.extend(display_blocks)
            return Group(*renderables)

        widget = Static(_markup(), classes="tool-result-msg")
        self.mount_widget(widget)

        def _log_visible_block(rich_markup: str) -> None:
            plain = self.strip_markup(rich_markup)
            self.bench_log(plain)

        def _should_show(rich_markup: str) -> bool:
            plain = self.strip_markup(rich_markup)
            if should_hide_benchmark_log_line_from_display(plain):
                return False
            return True

        class _SubagentOutputHandler:
            def __call__(self, rich_markup: str) -> None:
                _log_visible_block(rich_markup)
                if not _should_show(rich_markup):
                    return
                output_blocks.append((None, _render_block(rich_markup)))
                self._reindex()
                update_frame()

            def update_block(self, block_id: str, rich_markup: str) -> None:
                if not _should_show(rich_markup):
                    return
                index = block_indexes.get(block_id)
                if index is None:
                    output_blocks.append((block_id, _render_block(rich_markup)))
                    self._reindex()
                else:
                    output_blocks[index] = (block_id, _render_block(rich_markup))
                update_frame()

            def finalize_block(self, block_id: str, rich_markup: str) -> None:
                _log_visible_block(rich_markup)
                if not _should_show(rich_markup):
                    return
                index = block_indexes.get(block_id)
                if index is None:
                    output_blocks.append((block_id, _render_block(rich_markup)))
                else:
                    output_blocks[index] = (block_id, _render_block(rich_markup))
                self._reindex()
                update_frame()

            def _reindex(self) -> None:
                block_indexes.clear()
                for index, (block_id, _) in enumerate(output_blocks):
                    if block_id is not None:
                        block_indexes[block_id] = index

        def update_frame() -> None:
            self.update_widget(widget, _markup, scroll=False)

        return _SubagentOutputHandler()

    def _set_progress_completed_steps(self) -> None:
        pipeline = self.app._pipeline
        if pipeline is None:
            self.app.state.progress_total_steps = 0
            self.app.state.progress_completed_steps = 0
            percent = 0.0

            def _update_empty_progress() -> None:
                try:
                    self.app.query_one("#mode-progress", ProgressBar).update(
                        total=100,
                        progress=percent,
                    )
                    self.app._update_progress_meta_label()
                except Exception:
                    return

            self.app.call_later(_update_empty_progress)
            return
        total = pipeline.get_total_steps()
        if total <= 0:
            self.app.state.progress_total_steps = 0
            self.app.state.progress_completed_steps = 0

            def _update_zero_total_progress() -> None:
                try:
                    self.app._update_progress_meta_label()
                except Exception:
                    return

            self.app.call_later(_update_zero_total_progress)
            return

        pct, stage_cur, stage_den, _ = pipeline_header_progress(pipeline)
        self.app.state.progress_total_steps = stage_den
        self.app.state.progress_completed_steps = stage_cur
        percent = float(pct)

        def _update_progress_widgets() -> None:
            try:
                self.app.query_one("#mode-progress", ProgressBar).update(
                    total=100,
                    progress=percent,
                )
                self.app._update_progress_meta_label()
            except Exception:
                return

        self.app.call_later(_update_progress_widgets)

    @staticmethod
    def _event_data_field(data: Any, *names: str) -> Any:
        if isinstance(data, dict):
            for name in names:
                if name in data:
                    return data[name]
        for name in names:
            if hasattr(data, name):
                return getattr(data, name)
        return None

    @staticmethod
    def _nonnegative_int(value: Any) -> int | None:
        if value in (None, ""):
            return None
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if number >= 0 else None

    def _configured_context_token_limit(self) -> int | None:
        return self._nonnegative_int(
            context_window_tokens_from_payload(
                getattr(self.app.state, "model_capabilities", None)
            )
        )

    def _update_session_usage_info(self, data: Any) -> None:
        def _normalize_payload(payload: Any) -> Any:
            if payload is None:
                return None
            if isinstance(payload, dict):
                return payload
            to_dict = getattr(payload, "to_dict", None)
            if callable(to_dict):
                try:
                    return to_dict()
                except Exception:
                    return payload
            model_dump = getattr(payload, "model_dump", None)
            if callable(model_dump):
                try:
                    return model_dump()
                except Exception:
                    return payload
            return payload

        def _flatten_fields(payload: Any, prefix: str = "", depth: int = 0) -> dict[str, Any]:
            if depth > 3 or payload is None:
                return {}
            payload = _normalize_payload(payload)
            fields: dict[str, Any] = {}
            if isinstance(payload, (list, tuple)):
                for idx, item in enumerate(payload):
                    fields.update(_flatten_fields(item, f"{prefix}{idx}.", depth + 1))
                return fields
            if isinstance(payload, dict):
                items = payload.items()
            else:
                values = getattr(payload, "__dict__", None)
                if not isinstance(values, dict):
                    return {}
                items = values.items()
            for key, value in items:
                key_str = f"{prefix}{key}" if prefix else str(key)
                fields[key_str] = value
                if isinstance(value, dict) or hasattr(value, "__dict__"):
                    fields.update(_flatten_fields(value, f"{key_str}.", depth + 1))
            return fields

        def _scan_for_candidate(payload: Any, patterns: list[re.Pattern[str]]) -> Any:
            fields = _flatten_fields(payload)
            for key, value in fields.items():
                if value is None:
                    continue
                key_l = key.lower()
                if not any(p.search(key_l) for p in patterns):
                    continue
                return value
            return None

        def _parse_from_text(payload: Any) -> tuple[int | None, int | None]:
            if not isinstance(payload, str):
                return None, None
            match = re.search(r"context\s*[:=]?\s*(\d+)\s*/\s*(\d+)", payload, re.I)
            if match:
                return int(match.group(1)), int(match.group(2))
            match = re.search(r"(\d+)\s*/\s*(\d+)\s*context", payload, re.I)
            if match:
                return int(match.group(1)), int(match.group(2))
            return None, None

        def _find_usage_value(payload: Any, *names: str) -> Any:
            value = self._event_data_field(payload, *names)
            if value is not None:
                return value
            containers = ("usage", "context", "session", "info", "metadata")
            if isinstance(payload, dict):
                for container_key in containers:
                    nested = payload.get(container_key)
                    if nested is None:
                        continue
                    value = self._event_data_field(nested, *names)
                    if value is not None:
                        return value
                return None
            for container_key in containers:
                nested = getattr(payload, container_key, None)
                if nested is None:
                    continue
                value = self._event_data_field(nested, *names)
                if value is not None:
                    return value
            return None

        text_current, text_limit = _parse_from_text(data)
        limit_patterns = [
            re.compile(r"(context|token).*(limit|max|window|capacity)"),
            re.compile(r"(limit|max|window|capacity).*(context|token)"),
            re.compile(r"context_length"),
        ]
        current_patterns = [
            re.compile(r"(context|token).*(current|used|count)"),
            re.compile(r"(current|used|count).*(context|token)"),
            re.compile(r"context_tokens"),
            re.compile(r"tokens_used"),
        ]

        token_limit = self._nonnegative_int(
            _find_usage_value(
                data,
                "tokenLimit",
                "token_limit",
                "contextTokenLimit",
                "context_token_limit",
                "maxTokens",
                "max_tokens",
                "contextLength",
                "context_length",
                "contextWindow",
                "context_window",
            )
        )
        current_tokens = self._nonnegative_int(
            _find_usage_value(
                data,
                "currentTokens",
                "current_tokens",
                "contextTokens",
                "context_tokens",
                "usedTokens",
                "used_tokens",
                "tokenCount",
                "token_count",
                "tokensUsed",
            )
        )
        messages_length = self._nonnegative_int(
            _find_usage_value(
                data,
                "messagesLength",
                "messages_length",
                "messageCount",
                "message_count",
                "messages",
            )
        )

        if token_limit is None:
            token_limit = self._nonnegative_int(text_limit)
        if current_tokens is None:
            current_tokens = self._nonnegative_int(text_current)
        if token_limit is None:
            token_limit = self._nonnegative_int(_scan_for_candidate(data, limit_patterns))
        if current_tokens is None:
            current_tokens = self._nonnegative_int(_scan_for_candidate(data, current_patterns))
        configured_token_limit = self._configured_context_token_limit()
        if configured_token_limit is not None and (
            token_limit is None or configured_token_limit > token_limit
        ):
            token_limit = configured_token_limit

        if token_limit is None and current_tokens is None and messages_length is None:
            payload = _normalize_payload(data)
            if payload is None:
                self.bench_log("[debug] session.usage_info payload=None")
            else:
                text = str(payload)
                if len(text) > 600:
                    text = text[:600] + "..."
                self.bench_log(f"[debug] session.usage_info payload={text}")

        if token_limit is not None:
            self.app.state.session_context_token_limit = token_limit
        if current_tokens is not None:
            self.app.state.session_context_current_tokens = current_tokens
        if messages_length is not None:
            self.app.state.session_context_messages_length = messages_length

        if token_limit is not None or current_tokens is not None or messages_length is not None:
            self.app._update_context_usage_label()

    def _remember_subagent(self, data: Any) -> str:
        name = subagent_name_from_event_data(data)
        call_id = subagent_tool_call_id_from_event_data(data)
        agent_id = subagent_agent_id_from_event_data(data)
        if not name:
            name = agent_id or call_id
        key = self._subagent_key_for_data(data)
        if name and call_id:
            self._stream_state.subagent_names_by_call_id[call_id] = name
        if name and agent_id:
            self._stream_state.subagent_names_by_agent_id[agent_id] = name
        if key and call_id:
            self._stream_state.subagent_keys_by_call_id[call_id] = key
        if key and agent_id:
            self._stream_state.subagent_keys_by_agent_id[agent_id] = key
        if key and name:
            self._stream_state.subagent_titles_by_key[key] = name
        return name

    def _subagent_key_for_data(self, data: Any) -> str:
        agent_id = subagent_agent_id_from_event_data(data)
        call_id = subagent_tool_call_id_from_event_data(data)
        if agent_id and agent_id in self._stream_state.subagent_keys_by_agent_id:
            return self._stream_state.subagent_keys_by_agent_id[agent_id]
        if call_id and call_id in self._stream_state.subagent_keys_by_call_id:
            return self._stream_state.subagent_keys_by_call_id[call_id]
        if agent_id:
            return f"agent:{agent_id}"
        if call_id:
            return f"call:{call_id}"
        name = subagent_name_from_event_data(data)
        return f"name:{name}" if name else ""

    def _subagent_name_for_delta(self, data: Any) -> str:
        direct_name = subagent_name_from_event_data(data)
        if direct_name:
            return direct_name
        agent_id = subagent_agent_id_from_event_data(data)
        if agent_id and agent_id in self._stream_state.subagent_names_by_agent_id:
            return self._stream_state.subagent_names_by_agent_id[agent_id]
        call_id = subagent_tool_call_id_from_event_data(data)
        if call_id and call_id in self._stream_state.subagent_names_by_call_id:
            return self._stream_state.subagent_names_by_call_id[call_id]
        if agent_id:
            return agent_id
        if call_id:
            return call_id
        return ""

    @staticmethod
    def _subagent_status_label(status: str) -> str:
        if status == "completed":
            return "[green]completed[/green]"
        if status == "failed":
            return "[red]failed[/red]"
        return "[cyan]running[/cyan]"

    @staticmethod
    def _trim_subagent_text(content: str, *, max_lines: int = 60) -> str:
        lines = content.splitlines() or ([content] if content else [])
        if len(lines) <= max_lines:
            return "\n".join(lines)
        return f"... ({len(lines) - max_lines} lines above)\n" + "\n".join(lines[-max_lines:])

    def _render_subagent_frame(self, key: str) -> Group:
        title = self._stream_state.subagent_titles_by_key.get(key, key)
        status = self._stream_state.subagent_status_by_key.get(key, "running")
        reasoning = "".join(self._stream_state.subagent_reasoning_buffers.get(key, []))
        message = "".join(self._stream_state.subagent_message_buffers.get(key, []))
        tool_activity = "\n".join(self._stream_state.subagent_tool_buffers.get(key, []))
        parts: list[Any] = [
            Text.from_markup(
                f"[bold blue]Subagent {escape(title)}[/bold blue] "
                f"{self._subagent_status_label(status)}"
            )
        ]
        if reasoning:
            parts.append(Text("Thinking", style="bold magenta"))
            parts.append(RichMarkdown(self._trim_subagent_text(reasoning), style="dim"))
        if message:
            parts.append(Text("Output", style="bold"))
            parts.append(RichMarkdown(self._trim_subagent_text(message)))
        if tool_activity:
            parts.append(Text("Tools", style="bold yellow"))
            parts.append(Text.from_markup(self._trim_subagent_text(tool_activity, max_lines=80)))
        if len(parts) == 1:
            parts.append(Text("Waiting for streamed output...", style="dim"))
        return Group(*parts)

    def _ensure_subagent_frame(self, key: str, title: str) -> Static | None:
        if not key:
            return None
        if title and key not in self._stream_state.subagent_titles_by_key:
            self._stream_state.subagent_titles_by_key[key] = title
        self._stream_state.subagent_status_by_key.setdefault(key, "running")
        widget = cast(Static | None, self._stream_state.subagent_log_widgets.get(key))
        if widget is not None:
            return widget
        widget = Static(self._render_subagent_frame(key), classes="tool-result-msg")
        self._stream_state.subagent_log_widgets[key] = widget
        before = getattr(self.app.state, "streaming_widget", None) or getattr(
            self.app.state, "reasoning_widget", None
        )
        self.mount_widget(widget, before=before)
        return widget

    def _update_subagent_frame(self, key: str) -> None:
        widget = cast(Static | None, self._stream_state.subagent_log_widgets.get(key))
        if widget is not None:
            self.update_widget(widget, lambda: self._render_subagent_frame(key), scroll=False)

    def _handle_subagent_delta(self, event_type: SDKSessionEventType, data: Any) -> bool:
        key = self._subagent_key_for_data(data)
        title = self._subagent_name_for_delta(data)
        if not key and not title:
            return False
        text = subagent_delta_text_from_event_data(data)
        if not text:
            return True
        if not key:
            key = f"name:{title}"
        self._ensure_subagent_frame(key, title)
        if event_type in (
            SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            SDKSessionEventType.ASSISTANT_REASONING,
        ):
            self._stream_state.subagent_reasoning_buffers.setdefault(key, []).append(text)
            self._update_subagent_frame(key)
            return True
        self._stream_state.subagent_message_buffers.setdefault(key, []).append(text)
        self._update_subagent_frame(key)
        return True

    @staticmethod
    def _tool_call_id_from_data(data: Any) -> str:
        value = BenchmarkSessionController._event_data_field(data, "tool_call_id")
        return str(value) if value else ""

    @staticmethod
    def _tool_result_content(data: Any) -> str:
        result = BenchmarkSessionController._event_data_field(data, "result")
        if result is None:
            return ""
        content = BenchmarkSessionController._event_data_field(result, "content")
        if content:
            return str(content)
        detailed = BenchmarkSessionController._event_data_field(result, "detailed_content")
        return str(detailed) if detailed else ""

    def _append_subagent_tool_activity(self, key: str, rich_markup: str) -> None:
        if not key or not rich_markup:
            return
        self._stream_state.subagent_tool_buffers.setdefault(key, []).append(rich_markup)
        self._update_subagent_frame(key)

    def _handle_subagent_tool_start(self, data: Any) -> bool:
        parent_call_id = self._event_data_field(data, "parent_tool_call_id")
        if not parent_call_id:
            return False
        key = self._subagent_key_for_data(data)
        title = self._subagent_name_for_delta(data)
        if not key and not title:
            return False
        if not key:
            key = f"name:{title}"
        self._ensure_subagent_frame(key, title)

        child_call_id = self._tool_call_id_from_data(data)
        tool_name = str(self._event_data_field(data, "tool_name") or "?")
        arguments = self._event_data_field(data, "arguments")
        if child_call_id:
            self._stream_state.tool_names[child_call_id] = tool_name
            self._stream_state.subagent_tool_call_keys[child_call_id] = key
        args_dict = parse_tool_args(arguments)
        if tool_name == "write_file" and child_call_id:
            content = args_dict.get("content", "")
            if content:
                self._stream_state.pending_writes[child_call_id] = content
        if tool_name == "edit" and child_call_id:
            self._stream_state.pending_edits[child_call_id] = {
                "old_str": args_dict.get("old_str", ""),
                "new_str": args_dict.get("new_str", ""),
            }
        self._append_subagent_tool_activity(key, format_tool_start(tool_name, arguments))
        return True

    def _handle_subagent_tool_progress(self, data: Any) -> bool:
        child_call_id = self._tool_call_id_from_data(data)
        key = self._stream_state.subagent_tool_call_keys.get(child_call_id, "")
        if not key:
            return False
        tool_name = (
            self._event_data_field(data, "tool_name")
            or self._stream_state.tool_names.get(child_call_id, "?")
            or "?"
        )
        progress = self._event_data_field(data, "progress_message") or self._event_data_field(
            data,
            "partial_output",
        )
        if progress:
            self._append_subagent_tool_activity(
                key,
                f"[dim]tool {escape(str(tool_name))}: {escape(str(progress))}[/dim]",
            )
        return True

    def _handle_subagent_tool_complete(self, data: Any) -> bool:
        child_call_id = self._tool_call_id_from_data(data)
        key = self._stream_state.subagent_tool_call_keys.pop(child_call_id, "")
        if not key:
            parent_call_id = self._event_data_field(data, "parent_tool_call_id")
            if parent_call_id:
                key = self._subagent_key_for_data(data)
        if not key:
            return False

        tool_name = (
            self._event_data_field(data, "tool_name")
            or self._stream_state.tool_names.get(child_call_id, "tool")
            or "tool"
        )
        completion_denial = permission_denial_from_tool_completion_data(
            data,
            tool_name=str(tool_name),
            tool_call_id=child_call_id,
        )
        if completion_denial is not None:
            self._append_subagent_tool_activity(
                key,
                format_permission_denial(str(tool_name), completion_denial),
            )
            return True

        result_text = self._tool_result_content(data)
        written_content = self._stream_state.pending_writes.pop(child_call_id, "")
        edit_info = self._stream_state.pending_edits.pop(child_call_id, {})
        self._append_subagent_tool_activity(
            key,
            format_tool_result(
                str(tool_name),
                result_text,
                written_content=written_content,
                edit_info=edit_info,
            ),
        )
        return True

    async def persist_benchmark_result(self, workspace: Path, pipeline_state: Any) -> None:
        try:
            BenchmarkWorkspace.save_pipeline_log(workspace, pipeline_state)
        except TypeError:
            self.bench_log("Skipping pipeline stage log: pipeline state is not iterable.")

        collector_snapshot = (
            copy.deepcopy(self.app.state.benchmark_metrics_collector)
            if self.app.state.benchmark_metrics_collector is not None
            else None
        )
        pipeline_summary_snapshot = copy.deepcopy(pipeline_state.summary())
        model_id = self.app.state.model_id
        running_started_at = self.app.state.running_started_at
        last_turn_elapsed_seconds = self.app.state.last_llm_turn_elapsed_seconds
        input_tokens_run = self.app.state.run_input_tokens_total
        output_tokens_run = self.app.state.run_output_tokens_total
        response_length = len(self.app.state.response_buffer)
        reasoning_effort = self.app.state.reasoning

        async def _persist_snapshot() -> None:
            async with self._persist_lock:
                log_path = workspace / "benchmark.log"
                try:
                    with log_path.open("a", encoding="utf-8") as handle:

                        def _blog(text: str) -> None:
                            handle.write(self.strip_markup(text) + "\n")
                            handle.flush()

                        await persist_benchmark_result(
                            workspace=workspace,
                            pipeline_state=None,
                            pipeline_summary=pipeline_summary_snapshot,
                            save_pipeline_log_state=None,
                            workspace_manager=self.app._modelManager._workspace_mgr,
                            bench_log=_blog,
                            model_id=model_id,
                            reasoning_effort=reasoning_effort,
                            running_started_at=running_started_at,
                            metrics_collector=collector_snapshot,
                            last_turn_elapsed_seconds=last_turn_elapsed_seconds,
                            input_tokens_run=input_tokens_run,
                            output_tokens_run=output_tokens_run,
                            response_length=response_length,
                            coverage_timeout_seconds=self.coverage_timeout_seconds(),
                        )
                except Exception as exc:
                    try:
                        with log_path.open("a", encoding="utf-8") as handle:
                            handle.write(
                                self.strip_markup(
                                    f"[session] background metrics persistence failed: {exc}"
                                )
                                + "\n"
                            )
                    except Exception:
                        pass

        self.app.run_worker(
            _persist_snapshot(),
            exclusive=False,
            group="benchmark-metrics",
            exit_on_error=False,
            name=f"persist_metrics_{workspace.name}",
        )

    def _latest_lake_build_success(self, workspace: Path) -> bool:
        metrics = _load_run_metrics(workspace)
        if metrics is not None:
            return _lean_build_success(metrics)
        if self.app.state.benchmark_metrics_collector is not None:
            return self.app.state.benchmark_metrics_collector.lean_build_last_success
        return False

    async def handle_post_turn_completion(
        self,
        workspace: Path,
        container: Any,
        *,
        increment_turn_count: bool = True,
    ) -> None:
        if increment_turn_count:
            self.app.state.benchmark_turns_completed += 1

        if self.app.state.last_turn_session_error:
            if container.is_attached:
                await container.mount(
                    Static(
                        "[bold yellow]Turn ended with an error.[/bold yellow] "
                        "Use the follow-up box below to retry or continue.",
                        classes="meta-msg",
                    )
                )
                self._scroll_output_container(container)
            return

        if self._latest_lake_build_success(workspace):
            return

        self.bench_log(
            "[session] turn ended before Lean verification succeeded; waiting for manual follow-up"
        )
        if container.is_attached:
            self._scroll_output_container(container)

    async def _run_benchmark_turns(
        self,
        *,
        workspace: Path,
        benchmark_pipeline: Any,
        container: Any,
        user_prompt: str,
    ) -> None:
        current_prompt = user_prompt

        for attempt in range(1, _MAX_BENCHMARK_TURNS + 1):
            await self.run_session_turn(current_prompt, container)
            await self.persist_benchmark_result(workspace, benchmark_pipeline)
            self.app.state.benchmark_turns_completed = attempt

            if self.app.state.last_turn_session_error:
                await self.handle_post_turn_completion(
                    workspace,
                    container,
                    increment_turn_count=False,
                )
                return

            if self._latest_lake_build_success(workspace):
                return

            if attempt >= _MAX_BENCHMARK_TURNS:
                await self.handle_post_turn_completion(
                    workspace,
                    container,
                    increment_turn_count=False,
                )
                return

    async def run_session(
        self,
        *,
        workspace: Path,
        system_prompt: str,
        user_prompt: str,
        mode: str,
        verification_method: str,
        container: Any,
    ) -> None:
        log_path = workspace / "benchmark.log"
        self.app.state.bench_log_file = open(log_path, "w", encoding="utf-8")
        self.app._container = container
        self.app.state.last_turn_session_error = None
        self.app.state.live_output_widget = None
        self.app.state.live_output_lines = []
        self.app.state.live_output_title = ""
        self.bench_log(f"=== Benchmark started: {workspace.name} ({mode}) ===")
        self.bench_log(f"Workspace: {workspace}")
        self.bench_log(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        self.bench_log(f"SDK: {self.app.state.sdk_id}")
        self.bench_log(f"Provider: {self.app.state.provider_id}")
        self.bench_log(f"Verification method: {verification_method}")
        self.bench_log(f"Model: {self.app.state.model_id}")
        self.bench_log(f"Reasoning effort: {self.app.state.reasoning}")
        self.bench_log(f"System prompt:\n```md\n{system_prompt}\n```")
        self.bench_log("")

        self.app.state.run_input_tokens_total = 0
        self.app.state.run_output_tokens_total = 0
        metrics_collector = BenchmarkMetricsCollector()
        self.app.state.benchmark_metrics_collector = metrics_collector
        tools, benchmark_pipeline = create_benchmark_tools(
            workspace,
            on_output=self.on_tool_output,
            logger=self.app._modelManager._logger,
            specialist_runner=self.make_specialist_runner(workspace),
            metrics=metrics_collector,
            pipeline_mode=mode,
        )
        self.app._pipeline = benchmark_pipeline
        benchmark_pipeline.set_logger(self.bench_log)
        self.app._modelManager.set_pipeline(benchmark_pipeline)
        self.app._modelManager.set_permission_logger(self.bench_log)

        steps: list[str] = benchmark_pipeline.get_step_descriptions()
        self.app.state.step_mode = mode
        self.app.state.step_index = 1
        self.app.state.progress_total_steps = benchmark_pipeline.get_total_steps()
        self._set_progress_completed_steps()
        await container.mount(
            Static(
                f"[bold yellow]Step 1/{len(steps)}:[/bold yellow] {escape(steps[0])}",
                classes="meta-msg",
            )
        )
        if verification_method == "aeneas":
            prep_path = escape(str(workspace / "proofs"))
            self.mount_output(
                "[bold]Preparing Aeneas workspace:[/bold] "
                f"running charon/aeneas and initial lake build in [cyan]{prep_path}[/cyan].",
                "meta-msg",
            )
            await aeneas_init(workspace, self.on_tool_output)
            output = await run_cmd(
                "lake",
                "build",
                cwd=workspace / "proofs",
                on_output=self.on_tool_output,
                timeout=600,
            )
            if output["exit_code"] != 0:
                message = (
                    "Initial 'lake build' failed during pre-session workspace initialization.\n"
                    "Build output:\n"
                    f"{self._format_command_output(output)}"
                )
                self.app.state.last_turn_session_error = message
                self.bench_log(message)
                await container.mount(
                    Static(f"[red]{escape(message)}[/red]", classes="assistant-msg")
                )
                self._scroll_output_container(container)
                self.app._container = None
                if self.app.state.bench_log_file and not self.app.state.bench_log_file.closed:
                    self.app.state.bench_log_file.close()
                self.app.state.bench_log_file = None
                return

        try:
            mcp_servers = aeneas_mcp_server(mode, workspace / "proofs")
        except ValueError as exc:
            message = f"Lean workspace failed to load: {exc}"
            self.app.state.last_turn_session_error = message
            self.bench_log(message)
            await container.mount(Static(f"[red]{escape(message)}[/red]", classes="assistant-msg"))
            self._scroll_output_container(container)
            self.app._container = None
            if self.app.state.bench_log_file and not self.app.state.bench_log_file.closed:
                self.app.state.bench_log_file.close()
            self.app.state.bench_log_file = None
            return

        session_cfg = SessionConfiguration(
            client=self.app.state.sdk_id,
            provider_id=self.app.state.provider_id,
            provider_config=self.app.state.provider_config,
            model_capabilities=self.app.state.model_capabilities,
            model=self.app.state.model_id,
            streaming=True,
            system_prompt=system_prompt,
            tools=tools,
            permission_handler=self.app._modelManager.get_permission_handler(),
            mcp_servers=mcp_servers,
            working_directory=workspace,
            subagent_configurations=custom_agents_config(),
            default_agent_excluded_tools=DEFAULT_AGENT_EXCLUDED_TOOLS,
            include_sub_agent_streaming_events=True,
        )
        session_cfg.set_config_directory(workspace / "agent")
        session_cfg.skill_directories = benchmark_skill_directories(verification_method)
        session_cfg.reasoning_effort = self.app.state.reasoning or ""

        try:
            await self.app._modelManager.create_session(session_cfg)
            self.app._session = self.app._modelManager.get_active_session()
            self.bench_log("Successfully created agent session")
        except Exception as exc:
            self.app._session = None
            self.app.state.last_turn_session_error = str(exc)
            self.bench_log(str(exc))
            await container.mount(
                Static(f"[red]Session error: {escape(str(exc))}[/red]", classes="assistant-msg")
            )
            self._scroll_output_container(container)
            self.app._container = None
            if self.app.state.bench_log_file and not self.app.state.bench_log_file.closed:
                self.app.state.bench_log_file.close()
            self.app.state.bench_log_file = None
            return

        self.app._modelManager.add_session_callback(self.on_stream_event)
        self.bench_log(
            "[session] created session_id="
            f"{getattr(self.app._modelManager.get_active_session(), 'session_id', None)!r} "
            f"workspace_path={getattr(self.app._modelManager.get_active_session(), 'workspace_path', None)!r}"
        )

        await self._run_benchmark_turns(
            workspace=workspace,
            benchmark_pipeline=benchmark_pipeline,
            container=container,
            user_prompt=user_prompt,
        )

        if self.app.state.bench_log_file and not self.app.state.bench_log_file.closed:
            self.app.state.bench_log_file.close()
        self.app.state.bench_log_file = None

    async def run_session_turn(self, prompt: str, container: Any) -> None:
        session: SDKSession | None = self.app._modelManager.get_active_session()
        if session is None:
            session = getattr(self.app, "_session", None)
        if session is None:
            raise RuntimeError("No active agent session.")
        self.app._session = session

        self.app.state.last_turn_session_error = None
        self.app._container = container
        self.app.state.streaming_widget = None
        self.app.state.reasoning_widget = None
        self.app.state.reasoning_buffer = []
        self.app.state.response_buffer = []
        self.app.state.got_first_token = False
        self.app._t0 = time.monotonic()
        self.app.state.input_tokens = 0
        self.app.state.output_tokens = 0
        self.app.state.live_output_widget = None
        self.app.state.live_output_lines = []
        self.app.state.live_output_title = ""
        self._stream_state.reset()

        try:
            await send_prompt_and_wait_benchmark_turn(
                session,
                {"prompt": prompt, "timeout": 2400},
                debug_log=self.bench_log,
            )
        except (WorkerCancelled, asyncio.CancelledError):
            raise
        except Exception as exc:
            if self.app.state.manual_end_requested:
                self.bench_log(f"Session aborted during manual end: {exc}")
                raise asyncio.CancelledError from exc
            self.app.state.last_turn_session_error = str(exc)
            await container.mount(
                Static(
                    f"\n[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]",
                    classes="assistant-msg",
                )
            )
            self.bench_log(f"ERROR: {exc}")
            _log({"event": "benchmark_error", "error": str(exc)}, source="benchmark")
        finally:
            elapsed = time.monotonic() - self.app._t0
            self.app.state.last_llm_turn_elapsed_seconds = float(elapsed)
            self.app.state.run_input_tokens_total += self.app.state.input_tokens
            self.app.state.run_output_tokens_total += self.app.state.output_tokens
            workspace_string = (
                str(self.app._modelManager.getActiveWorkspace())
                if self.app._modelManager.getActiveWorkspace()
                else ""
            )
            _log(
                {
                    "event": "benchmark_session_done",
                    "workspace": workspace_string,
                    "model": self.app.state.model_id,
                    "response_length": len("".join(self.app.state.response_buffer)),
                    "input_tokens": self.app.state.input_tokens,
                    "output_tokens": self.app.state.output_tokens,
                    "elapsed_seconds": round(elapsed, 3),
                },
                source="benchmark",
            )

            self.flush_pending_ui_updates()
            self.app.state.streaming_widget = None
            self.app.state.reasoning_widget = None
            self.app.state.reasoning_buffer = []
            self.app.state.step_mode = None
            self.app.state.step_index = 0
            self.app.state.live_output_widget = None
            self.app.state.live_output_lines = []
            self.app.state.live_output_title = ""
            self._set_progress_completed_steps()
            self.app._container = None

            self.bench_log(f"\n=== Agent turn finished: {elapsed:.1f}s ===")
            meta_parts = [f"{elapsed:.1f}s"]
            if self.app.state.input_tokens or self.app.state.output_tokens:
                meta_parts.append(
                    f"{self.app.state.input_tokens:d} -> {self.app.state.output_tokens:d} tokens"
                )
            if container.is_attached:
                await container.mount(
                    Static(f"[dim]{' · '.join(meta_parts)}[/dim]", classes="meta-msg")
                )
                self._scroll_output_container(container)

    def on_stream_event(self, event: Any) -> None:  # noqa: C901
        raw_type = getattr(event, "type", None)
        try:
            event_type = SDKSessionEventType(getattr(raw_type, "value", raw_type))
        except ValueError:
            return
        data = event.data

        if event_type == SDKSessionEventType.ASSISTANT_USAGE:
            self.app.state.input_tokens += int(getattr(data, "input_tokens", 0))
            self.app.state.output_tokens += int(getattr(data, "output_tokens", 0))
            write_benchmark_session_trace(self.bench_log, event)
            return

        if event_type == SDKSessionEventType.SESSION_USAGE_INFO:
            self._update_session_usage_info(data)
            write_benchmark_session_trace(self.bench_log, event)
            return

        if event_type == SDKSessionEventType.SESSION_CONTEXT_CHANGED:
            self._update_session_usage_info(data)
            write_benchmark_session_trace(self.bench_log, event)
            return

        if event_type == SDKSessionEventType.SESSION_INFO:
            self._update_session_usage_info(data)
            write_benchmark_session_trace(self.bench_log, event)
            return

        write_benchmark_session_trace(self.bench_log, event)

        if event_type == SDKSessionEventType.ASSISTANT_TURN_START:
            self.app.state.streaming_widget = None
            self.app.state.response_buffer = []
            self.app.state.got_first_token = False
            self.app.state.reasoning_widget = None
            self.app.state.reasoning_buffer = []
            self._stream_state.subagent_message_widgets.clear()
            self._stream_state.subagent_message_buffers.clear()
            self._stream_state.subagent_reasoning_widgets.clear()
            self._stream_state.subagent_reasoning_buffers.clear()
            self._stream_state.subagent_tool_buffers.clear()
            self._stream_state.subagent_tool_call_keys.clear()
            return

        if event_type == SDKSessionEventType.ASSISTANT_TURN_END:
            if self.app.state.reasoning_buffer:
                self.bench_log(f"\nThinking: {''.join(self.app.state.reasoning_buffer)}")
            if self.app.state.response_buffer:
                self.bench_log(f"\nAgent: {''.join(self.app.state.response_buffer)}")
            self.flush_pending_ui_updates()
            return

        if event_type == SDKSessionEventType.ASSISTANT_REASONING_DELTA:
            if self._handle_subagent_delta(event_type, data):
                return
            text = getattr(data, "delta_content", "") or getattr(data, "reasoning_text", "") or ""
            if text:
                self.app.state.reasoning_buffer.append(text)
                if self.app.state.reasoning_widget:
                    self.update_widget(
                        self.app.state.reasoning_widget,
                        lambda: self.render_reasoning_content(
                            "".join(self.app.state.reasoning_buffer)
                        ),
                    )
                else:
                    full = "".join(self.app.state.reasoning_buffer)
                    self.app.state.reasoning_widget = Static(
                        self.render_reasoning_content(full),
                        classes="reasoning-msg",
                    )
                    self.mount_widget(self.app.state.reasoning_widget)
            return

        if event_type == SDKSessionEventType.ASSISTANT_REASONING:
            if self._handle_subagent_delta(event_type, data):
                return
            text = getattr(data, "reasoning_text", "") or ""
            if text and not self.app.state.reasoning_buffer:
                self.bench_log(f"\nThinking: {text}")
                self.mount_widget(
                    Static(self.render_reasoning_content(text), classes="reasoning-msg")
                )
            return

        if event_type == SDKSessionEventType.ASSISTANT_MESSAGE:
            if self._handle_subagent_delta(event_type, data):
                return
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_START:
            if self._handle_subagent_tool_start(data):
                return
            tool_name = getattr(data, "tool_name", "?") or "?"
            call_id = getattr(data, "tool_call_id", None)
            if call_id:
                self._stream_state.tool_names[call_id] = tool_name
            arguments = getattr(data, "arguments", None)
            if tool_name == "report_intent":
                args_dict = parse_tool_args(arguments)
                intent = args_dict.get("intent", "")
                if intent:
                    self.mount_output(f"\n[bold]{escape(intent)}[/bold]", "meta-msg")
                return
            if tool_name == "write_file":
                args_dict = parse_tool_args(arguments)
                content = args_dict.get("content", "")
                if call_id and content:
                    self._stream_state.pending_writes[call_id] = content
            if tool_name == "edit":
                args_dict = parse_tool_args(arguments)
                if call_id:
                    self._stream_state.pending_edits[call_id] = {
                        "old_str": args_dict.get("old_str", ""),
                        "new_str": args_dict.get("new_str", ""),
                    }
            self.begin_tool_output(str(tool_name))
            self.mount_output(format_tool_start(tool_name, arguments), "tool-msg")
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_COMPLETE:
            if self._handle_subagent_tool_complete(data):
                return
            self._set_progress_completed_steps()
            call_id = getattr(data, "tool_call_id", None)
            tool_name = getattr(data, "tool_name", None) or self._stream_state.tool_names.get(
                call_id or "", "tool"
            )
            if call_id:
                denial = self._stream_state.denied_tool_calls.pop(call_id, None)
                if denial is not None:
                    self._discard_pending_tool_preview(call_id)
                    self._stream_state.displayed_permission_denials.discard(call_id)
                    return

            completion_denial = permission_denial_from_tool_completion_data(
                data,
                tool_name=tool_name,
                tool_call_id=call_id or "",
            )
            if completion_denial is not None:
                self._show_permission_denial(completion_denial)
                return

            if tool_name in ("report_intent", "sql", "read_file"):
                return
            self.app.state.live_output_widget = None

            result = getattr(data, "result", None)
            result_text = str(getattr(result, "content", None) or "")
            written_content = self._stream_state.pending_writes.pop(call_id or "", "")
            edit_info = self._stream_state.pending_edits.pop(call_id or "", {})
            self.mount_output(
                format_tool_result(
                    tool_name,
                    result_text,
                    written_content=written_content,
                    edit_info=edit_info,
                ),
                "tool-result-msg",
            )
            return

        if event_type == SDKSessionEventType.PERMISSION_REQUESTED:
            info = permission_request_info_from_event_data(data)
            if info.request_id and info.tool_call_id:
                self._stream_state.permission_request_tool_call_ids[info.request_id] = (
                    info.tool_call_id
                )
            if info.request_id and info.tool_name:
                self._stream_state.permission_request_tool_names[info.request_id] = info.tool_name
            if info.tool_call_id and info.tool_name:
                self._stream_state.tool_names.setdefault(info.tool_call_id, info.tool_name)
            return

        if event_type == SDKSessionEventType.PERMISSION_COMPLETED:
            denial = permission_denial_from_completed_event_data(
                data,
                request_tool_call_ids=self._stream_state.permission_request_tool_call_ids,
                request_tool_names=self._stream_state.permission_request_tool_names,
                tool_names=self._stream_state.tool_names,
            )
            if denial is not None:
                self._show_permission_denial(denial)
            request_id = getattr(data, "request_id", None)
            if request_id:
                self._stream_state.permission_request_tool_call_ids.pop(request_id, None)
                self._stream_state.permission_request_tool_names.pop(request_id, None)
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_PROGRESS:
            if self._handle_subagent_tool_progress(data):
                return
            tool_name = getattr(data, "tool_name", "?") or "?"
            progress = getattr(data, "progress_message", "") or ""
            if progress:
                self.on_tool_output(f"{tool_name}: {progress}")
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_PARTIAL_RESULT:
            if self._handle_subagent_tool_progress(data):
                return
            partial = getattr(data, "partial_output", "") or ""
            if partial:
                for line in str(partial).splitlines() or [str(partial)]:
                    self.on_tool_output(line)
            return

        if event_type == SDKSessionEventType.SESSION_ERROR:
            message = getattr(data, "message", "") or "Unknown error"
            err_type = getattr(data, "error_type", "") or ""
            label = f"[bold red]Error:[/bold red] {escape(message)}"
            if err_type:
                label += f" [dim]({escape(err_type)})[/dim]"
            self.mount_output(label, "error-msg")
            return

        if event_type == SDKSessionEventType.SESSION_WARNING:
            message = getattr(data, "message", "") or str(data)
            self.mount_output(
                f"[bold yellow]Warning:[/bold yellow] {escape(message)}", "session-msg"
            )
            return

        if event_type == SDKSessionEventType.SESSION_INFO:
            message = getattr(data, "message", "") or str(data)
            self.mount_output(f"[dim]Info: {escape(message)}[/dim]", "session-msg")
            return

        if event_type == SDKSessionEventType.SESSION_COMPACTION_START:
            self.mount_output("[dim]Context compaction starting...[/dim]", "meta-msg")
            return

        if event_type == SDKSessionEventType.SESSION_COMPACTION_COMPLETE:
            pre = getattr(data, "pre_compaction_tokens", "?")
            post = getattr(data, "post_compaction_tokens", "?")
            self.mount_output(f"[dim]Context compacted: {pre} -> {post} tokens[/dim]", "meta-msg")
            return

        if event_type == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA:
            if self._handle_subagent_delta(event_type, data):
                return
            delta = getattr(data, "delta_content", "") or ""
            if not delta:
                return
            if not self.app.state.got_first_token:
                self.app.state.got_first_token = True
                self.app.state.streaming_widget = assistant_message(
                    self.render_assistant_markdown(delta)
                )
                self.app.state.response_buffer = [delta]
                container = self.app._container
                widget = self.app.state.streaming_widget
                if container is not None:

                    async def _do_mount_msg() -> None:
                        await container.mount(widget)
                        self._scroll_output_container(container)

                    self.app.call_later(_do_mount_msg)
                return
            self.app.state.response_buffer.append(delta)
            if self.app.state.streaming_widget:
                self.update_widget(
                    self.app.state.streaming_widget,
                    lambda: self.render_assistant_content("".join(self.app.state.response_buffer)),
                )
            return

        if event_type == SDKSessionEventType.SUBAGENT_STARTED:
            name = self._remember_subagent(data) or "?"
            key = self._subagent_key_for_data(data) or f"name:{name}"
            self._stream_state.subagent_status_by_key[key] = "running"
            self._ensure_subagent_frame(key, name)
            self.bench_log(f"Subagent {name} started")
            return

        if event_type == SDKSessionEventType.SUBAGENT_COMPLETED:
            name = self._remember_subagent(data) or "?"
            key = self._subagent_key_for_data(data) or f"name:{name}"
            record_native_subagent_event(
                self.app._pipeline,
                event_type,
                data,
                recorded_keys=self._stream_state.recorded_native_subagents,
            )
            self._set_progress_completed_steps()
            self._stream_state.subagent_status_by_key[key] = "completed"
            self._ensure_subagent_frame(key, name)
            self._update_subagent_frame(key)
            full_msg = "".join(self._stream_state.subagent_message_buffers.get(key, []))
            if full_msg:
                self.bench_log(f"Subagent {name}: {full_msg}")
            full_thinking = "".join(self._stream_state.subagent_reasoning_buffers.get(key, []))
            if full_thinking:
                self.bench_log(f"Subagent {name} thinking: {full_thinking}")
            self.bench_log(f"Subagent {name} completed")
            return

        if event_type == SDKSessionEventType.SUBAGENT_FAILED:
            name = self._remember_subagent(data) or "?"
            key = self._subagent_key_for_data(data) or f"name:{name}"
            record_native_subagent_event(
                self.app._pipeline,
                event_type,
                data,
                recorded_keys=self._stream_state.recorded_native_subagents,
            )
            self._set_progress_completed_steps()
            self._stream_state.subagent_status_by_key[key] = "failed"
            self._ensure_subagent_frame(key, name)
            self._update_subagent_frame(key)
            full_msg = "".join(self._stream_state.subagent_message_buffers.get(key, []))
            if full_msg:
                self.bench_log(f"Subagent {name}: {full_msg}")
            full_thinking = "".join(self._stream_state.subagent_reasoning_buffers.get(key, []))
            if full_thinking:
                self.bench_log(f"Subagent {name} thinking: {full_thinking}")
            self.bench_log(f"Subagent {name} failed")


from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from src.tui.benchmark.screen import BenchmarkApp
