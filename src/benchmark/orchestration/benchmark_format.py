"""Formatting helpers for benchmark session output.

This module contains all formatting-related functions, constants, and helpers
for rendering benchmark session events, tool calls, and results as Rich markup.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Any, Callable

from rich.markup import escape

from src.models.model_interface import SDKSessionEventType


# ---------------------------------------------------------------------------
# Text helpers (match TUI behavior)
# ---------------------------------------------------------------------------

_MARKUP_STRIP_RE = re.compile(r"(?<!#)\[/?[A-Za-z0-9_# -]+\]")


def strip_markup(text: str) -> str:
    """Strip Rich markup tags from text."""
    return _MARKUP_STRIP_RE.sub("", text)


def truncate(text: str, max_len: int = 500) -> str:
    """Truncate text to max_len, showing ellipsis and length if truncated."""
    if len(text) <= max_len:
        return text
    half = max_len // 2
    return text[:half] + f"\n… ({len(text) - max_len} chars truncated) …\n" + text[-half:]


# ---------------------------------------------------------------------------
# Event data extraction helpers
# ---------------------------------------------------------------------------

def _camel_case(name: str) -> str:
    """Convert snake_case to camelCase."""
    first, *rest = name.split("_")
    return first + "".join(part[:1].upper() + part[1:] for part in rest)


def _event_attr(obj: Any, name: str, default: Any = None) -> Any:
    """Get attribute from dict or object, trying both snake_case and camelCase."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, obj.get(_camel_case(name), default))
    return getattr(obj, name, getattr(obj, _camel_case(name), default))


def _event_value(value: Any) -> str:
    """Extract value from enum-like or raw value."""
    raw = getattr(value, "value", value)
    if raw is None:
        return ""
    return str(raw)


def _event_str_attr(obj: Any, name: str) -> str:
    """Get string attribute from event data."""
    return _event_value(_event_attr(obj, name, ""))


def _event_list_attr(obj: Any, name: str) -> list[str]:
    """Get list attribute from event data."""
    raw = _event_attr(obj, name, None)
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(item) for item in raw if item is not None]
    return [str(raw)]


# ---------------------------------------------------------------------------
# Permission formatting
# ---------------------------------------------------------------------------

_PERMISSION_TOOL_NAME_MAP: dict[str, str] = {
    "read": "read_file",
    "write": "write_file",
}


def _normalize_permission_tool_name(tool_name: str, kind: str = "") -> str:
    """Normalize permission tool name."""
    raw = tool_name or kind
    return _PERMISSION_TOOL_NAME_MAP.get(raw, raw)


def subagent_name_from_event_data(data: Any) -> str:
    """Extract subagent name from event data."""
    return (
        _event_str_attr(data, "agent_name")
        or _event_str_attr(data, "agent_display_name")
        or _event_str_attr(data, "name")
        or _event_str_attr(data, "agent_type")
    )


def subagent_tool_call_id_from_event_data(data: Any) -> str:
    """Extract subagent tool call ID from event data."""
    return _event_str_attr(data, "parent_tool_call_id") or _event_str_attr(data, "tool_call_id")


def subagent_agent_id_from_event_data(data: Any) -> str:
    """Extract subagent agent ID from event data."""
    return _event_str_attr(data, "agent_id") or _event_str_attr(data, "agentId")


def subagent_delta_text_from_event_data(data: Any) -> str:
    """Extract delta text from subagent event data."""
    return (
        _event_str_attr(data, "delta_content")
        or _event_str_attr(data, "reasoning_text")
        or _event_str_attr(data, "content")
    )


def pipeline_tool_for_subagent_name(agent_name: str) -> str | None:
    """Map subagent name to pipeline tool name."""
    from src.benchmark.orchestration.benchmark_session import SUBAGENT_AGENT_TO_PIPELINE_TOOL
    return SUBAGENT_AGENT_TO_PIPELINE_TOOL.get(agent_name)


def record_native_subagent_event(
    pipeline_state: Any | None,
    event_type: Any,
    data: Any,
    *,
    recorded_keys: set[str] | None = None,
) -> None:
    """Record native subagent event in pipeline state."""

    if pipeline_state is None or event_type not in (
        SDKSessionEventType.SUBAGENT_COMPLETED,
        SDKSessionEventType.SUBAGENT_FAILED,
    ):
        return
    agent_name = subagent_name_from_event_data(data)
    pipeline_tool = pipeline_tool_for_subagent_name(agent_name)
    if not pipeline_tool:
        return
    key = "|".join(
        [
            event_type.value,
            subagent_tool_call_id_from_event_data(data),
            subagent_agent_id_from_event_data(data),
            agent_name,
        ]
    )
    if recorded_keys is not None:
        if key in recorded_keys:
            return
        recorded_keys.add(key)
    duration_ms = _event_str_attr(data, "duration_ms")
    duration_seconds: float | None = None
    if duration_ms:
        try:
            duration_seconds = float(duration_ms) / 1000.0
        except ValueError:
            duration_seconds = None
    exit_code = 0 if event_type == SDKSessionEventType.SUBAGENT_COMPLETED else -1
    error = _event_str_attr(data, "error")
    pipeline_state.record(
        tool_name=pipeline_tool,
        exit_code=exit_code,
        stdout=f"Subagent {agent_name} completed" if exit_code == 0 else "",
        stderr=error if exit_code != 0 else "",
        duration_seconds=duration_seconds,
    )


@dataclass(frozen=True)
class PermissionRequestInfo:
    """Permission request information extracted from event data."""

    request_id: str = ""
    tool_call_id: str = ""
    tool_name: str = ""
    kind: str = ""


@dataclass(frozen=True)
class PermissionDenial:
    """Permission denial information."""

    request_id: str = ""
    tool_call_id: str = ""
    tool_name: str = ""
    kind: str = ""
    feedback: str = ""
    message: str = ""
    path: str = ""
    rules: tuple[str, ...] = ()


def permission_request_info_from_event_data(data: Any) -> PermissionRequestInfo:
    """Extract permission request info from event data."""
    request = _event_attr(data, "permission_request", None)
    request_id = _event_str_attr(data, "request_id")
    tool_call_id = _event_str_attr(request, "tool_call_id") or _event_str_attr(
        data, "tool_call_id"
    )
    kind = _event_value(_event_attr(request, "kind", None) or _event_attr(data, "kind", None))
    raw_tool_name = _event_str_attr(request, "tool_name") or _event_str_attr(data, "tool_name")
    tool_name = _normalize_permission_tool_name(raw_tool_name, kind)
    return PermissionRequestInfo(
        request_id=request_id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        kind=kind,
    )


def permission_completed_result_kind(data: Any) -> str:
    """Extract result kind from permission completed event."""
    result = _event_attr(data, "result", None)
    return _event_value(_event_attr(result, "kind", None) or _event_attr(data, "kind", None))


def permission_result_is_denied(kind: str) -> bool:
    """Check if permission result is denied."""
    return kind.startswith("denied")


def permission_denial_from_completed_event_data(
    data: Any,
    *,
    request_tool_call_ids: dict[str, str],
    request_tool_names: dict[str, str],
    tool_names: dict[str, str],
) -> PermissionDenial | None:
    """Extract permission denial from completed event data."""
    kind = permission_completed_result_kind(data)
    if not permission_result_is_denied(kind):
        return None

    result = _event_attr(data, "result", None)
    request_id = _event_str_attr(data, "request_id")
    tool_call_id = (
        _event_str_attr(data, "tool_call_id") or request_tool_call_ids.get(request_id, "")
    )
    tool_name = (
        _event_str_attr(data, "tool_name")
        or request_tool_names.get(request_id, "")
        or tool_names.get(tool_call_id, "")
        or "tool"
    )
    feedback = _event_str_attr(result, "feedback") or _event_str_attr(data, "feedback")
    message = (
        _event_str_attr(result, "message")
        or _event_str_attr(data, "message")
        or _event_str_attr(result, "detailed_content")
        or _event_str_attr(result, "content")
    )
    path = _event_str_attr(result, "path") or _event_str_attr(data, "path")
    rules = tuple(_event_list_attr(result, "rules") or _event_list_attr(data, "rules"))
    return PermissionDenial(
        request_id=request_id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        kind=kind,
        feedback=feedback,
        message=message,
        path=path,
        rules=rules,
    )


def permission_denial_from_tool_completion_data(
    data: Any,
    *,
    tool_name: str,
    tool_call_id: str,
) -> PermissionDenial | None:
    """Extract permission denial from tool completion data."""
    result = _event_attr(data, "result", None)
    kind = _event_value(_event_attr(result, "kind", None))
    if not permission_result_is_denied(kind):
        return None
    return PermissionDenial(
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        kind=kind,
        feedback=_event_str_attr(result, "feedback"),
        message=(
            _event_str_attr(result, "message")
            or _event_str_attr(result, "detailed_content")
            or _event_str_attr(result, "content")
        ),
        path=_event_str_attr(result, "path"),
        rules=tuple(_event_list_attr(result, "rules")),
    )


def format_permission_denial(tool_name: str, denial: PermissionDenial) -> str:
    """Format permission denial as Rich markup."""
    label_name = tool_name or denial.tool_name or "tool"
    label = (
        f"[bold red]✘ {escape(label_name)} request denied by permission handler[/bold red]"
    )
    if denial.kind != "denied-interactively-by-user":
        label += f" [dim]({escape(denial.kind)})[/dim]"

    details: list[str] = []
    if denial.feedback:
        details.append(f"[red]{escape(truncate(denial.feedback, 800))}[/red]")
    if denial.message and denial.message != denial.feedback:
        details.append(f"[dim]{escape(truncate(denial.message, 800))}[/dim]")
    if denial.path and denial.path != "/":
        details.append(f"[dim]path={escape(denial.path)}[/dim]")
    if denial.rules:
        details.append(f"[dim]rule: {escape('; '.join(denial.rules))}[/dim]")
    return "\n".join([label, *details])


# ---------------------------------------------------------------------------
# Tool formatting
# ---------------------------------------------------------------------------

_TOOL_ICONS: dict[str, str] = {
    "subagent_generate_rust_tests": "🤖",
    "subagent_write_rust_tests": "🤖",
    "subagent_write_rust_property_tests": "🤖",
    "subagent_add_hax_annotations": "🤖",
    "aeneas_init_subagent": "🤖",
    "lean_evaluation": "🔍",
    "read_file": "📄",
    "write_file": "📝",
    "edit": "✏️",
    "list_files": "📂",
    "cargo_build": "📦",
    "cargo_test": "🧪",
    "cargo_hax_into_lean": "🔀",
    "lake_build": "🛠️",
    "hax-toolchain": "🔗",
}

LIVE_OUTPUT_TOOLS: set[str] = {
    "cargo_build",
    "cargo_test",
    "cargo_hax_into_lean",
    "lake_build",
    "hax-toolchain",
}


def parse_tool_args(args: Any) -> dict[str, Any]:
    """Parse tool arguments from various formats."""
    if not args:
        return {}
    if isinstance(args, dict):
        return args
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, ValueError):
            pass
    result: dict[str, Any] = {}
    for attr in (
        "path",
        "content",
        "lean_dir",
        "description",
        "query",
        "old_str",
        "new_str",
        "tests_path",
        "unit_tests_path",
        "prop_tests_path",
        "spec_path",
    ):
        val = getattr(args, attr, None)
        if val is not None:
            result[attr] = val
    return result


def parse_tool_result(result_text: str) -> dict[str, Any]:
    """Parse tool result text into dict."""
    if not result_text:
        return {}
    try:
        parsed = json.loads(result_text)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, ValueError):
        pass
    try:
        parsed = ast.literal_eval(result_text)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, SyntaxError):
        pass
    return {}


def format_tool_start(tool_name: str, args: Any) -> str:
    """Format tool execution start message."""
    icon = _TOOL_ICONS.get(tool_name, "⚙")
    args_dict = parse_tool_args(args)

    if tool_name == "read_file":
        path = args_dict.get("path", "?")
        return f"\n{icon} [bold]Reading[/bold] [cyan]{escape(path)}[/cyan]"

    if tool_name == "subagent_generate_rust_tests":
        unit_path = args_dict.get("unit_tests_path", "tests/test_unit.rs")
        prop_path = args_dict.get("prop_tests_path", "tests/test_prop.rs")
        return (
            f"\n{icon} [bold blue]Subagents[/bold blue] Rust Test Generators in progress… "
            f"[dim]→ {escape(unit_path)}, {escape(prop_path)}[/dim]"
        )

    if tool_name == "subagent_write_rust_tests":
        path = args_dict.get("tests_path", "tests/test_unit.rs")
        return (
            f"\n{icon} [bold blue]Subagent[/bold blue] Rust Test Writer in progress… "
            f"[dim]→ {escape(path)}[/dim]"
        )

    if tool_name == "subagent_write_rust_property_tests":
        path = args_dict.get("tests_path", "tests/test_prop.rs")
        return (
            f"\n{icon} [bold blue]Subagent[/bold blue] Rust Property Test Writer in progress… "
            f"[dim]→ {escape(path)}[/dim]"
        )

    if tool_name == "subagent_add_hax_annotations":
        path = args_dict.get("spec_path", "specs/hax_annotations.txt")
        return (
            f"\n{icon} [bold blue]Subagent[/bold blue] Hax Annotator in progress… "
            f"[dim]→ {escape(path)}[/dim]"
        )

    if tool_name == "aeneas_init_subagent":
        path = args_dict.get("exclusions_path", "specs/aeneas_exclusions.txt")
        return (
            f"\n{icon} [bold blue]Subagent[/bold blue] Aeneas Init in progress… "
            f"[dim]→ {escape(path)}[/dim]"
        )

    if tool_name == "lean_evaluation":
        spec_path = args_dict.get("spec_path", "proofs/<crate>/Spec/Basic.lean")
        return (
            f"\n{icon} [bold blue]Evaluating[/bold blue] Lean proofs… "
            f"[dim]→ {escape(spec_path)}[/dim]"
        )

    if tool_name == "write_file":
        path = args_dict.get("path", "?")
        return f"\n{icon} [bold]Writing to[/bold] [cyan]{escape(path)}[/cyan]"

    if tool_name == "edit":
        path = args_dict.get("path", "?")
        return f"\n{icon} [bold]Editing[/bold] [cyan]{escape(path)}[/cyan]"

    if tool_name == "list_files":
        path = args_dict.get("path", ".")
        return f"\n{icon} [bold]Listing[/bold] [cyan]{escape(path)}[/cyan]"

    if tool_name == "cargo_build":
        return f"\n{icon} [bold]Running cargo build…[/bold]"

    if tool_name == "cargo_test":
        return f"\n{icon} [bold]Running cargo test…[/bold]"

    if tool_name == "cargo_hax_into_lean":
        return f"\n{icon} [bold]Translating Rust → Lean with hax…[/bold]"

    if tool_name == "lake_build":
        lean_dir = args_dict.get("lean_dir", "proofs")
        return f"\n{icon} [bold] Running lake build[/bold] in [cyan]{escape(lean_dir)}[/cyan]…"

    if tool_name == "hax-toolchain":
        return f"\n{icon} [bold]Running hax toolchain (hax → build → lake)…[/bold]"

    args_str = ""
    if args_dict:
        try:
            args_str = json.dumps(args_dict, indent=None, default=str)
        except Exception:
            args_str = str(args_dict)
        args_str = truncate(args_str, 600)
    label = f"\n⚙ [bold yellow]Tool call:[/bold yellow] [b]{escape(tool_name)}[/b]"
    if args_str:
        label += f"\n[dim]{escape(args_str)}[/dim]"
    return label


def format_command_result(tool_name: str, parsed: dict[str, Any], raw: str) -> str:
    """Format command tool result (cargo build/test, lake build, etc.)."""
    _CMD_LABELS = {
        "cargo_build": "Build",
        "cargo_test": "Tests",
        "cargo_hax_into_lean": "Hax translation",
        "lake_build": "Lean verification",
        "hax-toolchain": "Hax toolchain",
    }
    label = _CMD_LABELS.get(tool_name, tool_name)
    exit_code = parsed.get("exit_code")
    error_msg = parsed.get("error", "")

    if error_msg and exit_code == -1:
        return f"[bold red]⛔ {escape(label)}:[/bold red] {escape(error_msg)}"

    if exit_code == 0:
        if tool_name in LIVE_OUTPUT_TOOLS:
            return f"[bold green]✔ {escape(label)} succeeded[/bold green]"
        stdout = parsed.get("stdout", "").strip()
        if stdout:
            preview = truncate(stdout, 2400)
            return (
                f"[bold green]✔ {escape(label)} succeeded[/bold green]\n"
                f"[dim]{escape(preview)}[/dim]"
            )
        return f"[bold green]✔ {escape(label)} succeeded[/bold green]"

    if exit_code is not None and exit_code != 0:
        stderr = parsed.get("stderr", "").strip()
        stdout = parsed.get("stdout", "").strip()
        output = stderr or stdout or "(no output)"
        preview = truncate(output, 800)
        return (
            f"[bold red]✘ {escape(label)} failed[/bold red] "
            f"[dim](exit code {exit_code})[/dim]\n"
            f"[red]{escape(preview)}[/red]"
        )

    truncated = truncate(raw, 800)
    return f"[bold yellow]{escape(tool_name)}:[/bold yellow]\n[dim]{escape(truncated)}[/dim]"


def format_edit_result(parsed: dict[str, Any], raw: str, edit_info: dict[str, str]) -> str:
    """Format edit tool result."""
    if "error" in parsed:
        return f"[red]✘ Edit failed: {escape(str(parsed['error']))}[/red]"
    old_str = edit_info.get("old_str", "")
    new_str = edit_info.get("new_str", "")
    if old_str or new_str:
        old_preview = truncate(old_str.strip(), 600)
        new_preview = truncate(new_str.strip(), 600)
        return (
            f"[green]✔ Edit applied[/green]\n"
            f"[dim]{'─' * 40}[/dim]\n"
            f"[red]- {escape(old_preview)}[/red]\n"
            f"[green]+ {escape(new_preview)}[/green]\n"
            f"[dim]{'─' * 40}[/dim]"
        )
    return "[green]✔ Edit applied[/green]"


def format_tool_result(
    tool_name: str,
    result_text: str,
    *,
    written_content: str = "",
    edit_info: dict[str, str] | None = None,
) -> str:
    """Format tool execution result as Rich markup."""
    parsed = parse_tool_result(result_text)
    if tool_name == "edit":
        return format_edit_result(parsed, result_text, edit_info or {})

    if tool_name == "write_file":
        status = parsed.get("status", "")
        path = parsed.get("path", "")
        if "error" in parsed:
            return f"[red]✘ Write failed: {escape(parsed['error'])}[/red]"
        header = (
            f"[green]✔ Written to[/green] [cyan]{escape(path)}[/cyan]"
            if status == "ok" and path
            else f"[green]✔[/green] {escape(tool_name)}"
        )
        if written_content:
            preview = truncate(written_content.strip(), 800)
            return (
                f"{header}\n"
                f"[dim]{'─' * 40}[/dim]\n"
                f"[dim]{escape(preview)}[/dim]\n"
                f"[dim]{'─' * 40}[/dim]"
            )
        return header

    if tool_name in (
        "subagent_generate_rust_tests",
        "subagent_write_rust_tests",
        "subagent_write_rust_property_tests",
        "subagent_add_hax_annotations",
        "aeneas_init_subagent",
    ):
        if "error" in parsed:
            return f"[bold red]✘ Subagent blocked:[/bold red] {escape(str(parsed['error']))}"
        if parsed.get("exit_code") == 0:
            subagent = parsed.get("subagent", tool_name)
            details = []
            if "path" in parsed:
                details.append(f"path={parsed['path']}")
            if "generated_tests" in parsed:
                details.append(f"tests={parsed['generated_tests']}")
            if "annotated_functions" in parsed:
                details.append(f"annotated={parsed['annotated_functions']}")
            if "excluded_functions" in parsed:
                details.append(f"excluded={parsed['excluded_functions']}")
            if "spec_path" in parsed:
                details.append(f"spec={parsed['spec_path']}")
            if "exclusions_path" in parsed:
                details.append(f"exclusions={parsed['exclusions_path']}")
            detail_text = f" [dim]({' | '.join(details)})[/dim]" if details else ""
            return (
                f"[bold blue]▸ Subagent completed:[/bold blue] {escape(str(subagent))}{detail_text}"
            )

    if tool_name == "list_files":
        if "error" in parsed:
            return f"[red]✘ {escape(parsed['error'])}[/red]"
        entries = parsed.get("entries", [])
        path = parsed.get("path", ".")
        if entries:
            listing = "  ".join(entries[:30])
            extra = f" (+{len(entries) - 30} more)" if len(entries) > 30 else ""
            return (
                f"[green]✔[/green] [dim]{escape(path)}/[/dim]\n"
                f"[dim]{escape(listing)}{extra}[/dim]"
            )
        return f"[green]✔[/green] [dim]{escape(path)}/ (empty)[/dim]"

    if tool_name in ("cargo_build", "cargo_test", "cargo_hax_into_lean", "lake_build", "hax-toolchain"):
        return format_command_result(tool_name, parsed, result_text)

    if result_text:
        truncated = truncate(result_text, 800)
        return (
            f"[bold yellow]{escape(tool_name)}:[/bold yellow]\n" f"[dim]{escape(truncated)}[/dim]"
        )
    return f"[bold yellow]{escape(tool_name)}:[/bold yellow] [dim](no output)[/dim]"


# ---------------------------------------------------------------------------
# Session trace logging
# ---------------------------------------------------------------------------

def iter_benchmark_session_trace_lines(event: Any) -> list[str]:
    """Structured lines for ``benchmark.log``: session / agent state (Copilot SDK events).

    Skips high-frequency streaming deltas. Used by CLI and TUI so logs match.
    """

    prefix = "[session]"
    et = event.type
    eid = getattr(event, "id", None)
    eid_s = (repr(eid)[:12] + "…") if eid else "?"

    if et in (
        SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
        SDKSessionEventType.ASSISTANT_REASONING_DELTA,
        SDKSessionEventType.ASSISTANT_STREAMING_DELTA,
    ):
        return []

    if et == SDKSessionEventType.ASSISTANT_USAGE:
        data = event.data
        inp = int(getattr(data, "input_tokens", 0) or 0)
        out = int(getattr(data, "output_tokens", 0) or 0)
        return [f"{prefix} assistant.usage in={inp} out={out} event_id={eid_s}"]

    if et == SDKSessionEventType.ASSISTANT_TURN_START:
        return [f"{prefix} assistant.turn_start event_id={eid_s}"]

    if et == SDKSessionEventType.ASSISTANT_TURN_END:
        return [f"{prefix} assistant.turn_end event_id={eid_s}"]

    if et == SDKSessionEventType.ASSISTANT_MESSAGE:
        content = getattr(event.data, "content", "") or ""
        return [
            f"{prefix} assistant.message event_id={eid_s} "
            f"content_len={len(content)} preview={truncate(content, 200)!r}"
        ]

    if et == SDKSessionEventType.ASSISTANT_REASONING:
        content = (
            getattr(event.data, "content", "")
            or getattr(event.data, "reasoning_text", "")
            or ""
        )
        return [
            f"{prefix} assistant.reasoning event_id={eid_s} "
            f"content_len={len(content)} preview={truncate(content, 200)!r}"
        ]

    if et == SDKSessionEventType.SESSION_IDLE:
        data = event.data
        bt = getattr(data, "background_tasks", None)
        # Inline the idle check to avoid circular import
        ev_type = getattr(event.type, "value", event.type)
        complete = False
        if ev_type == SDKSessionEventType.SESSION_IDLE.value:
            agents = getattr(bt, "agents", None) or [] if bt else []
            shells = getattr(bt, "shells", None) or [] if bt else []
            complete = len(agents) == 0 and len(shells) == 0
        lines = [
            f"{prefix} session.idle event_id={eid_s} completes_benchmark_turn={complete}",
        ]
        if bt is None:
            lines.append(f"{prefix}   background_tasks: <absent>")
        else:
            agents = getattr(bt, "agents", None) or []
            shells = getattr(bt, "shells", None) or []
            lines.append(f"{prefix}   background_tasks agents={len(agents)} shells={len(shells)}")
            for i, a in enumerate(agents[:12]):
                desc = getattr(a, "description", None) or ""
                lines.append(
                    f"{prefix}     agent[{i}] id={getattr(a, 'agent_id', '?')!r} "
                    f"type={getattr(a, 'agent_type', '?')!r} "
                    f"desc={truncate(str(desc), 120)!r}"
                )
            if len(agents) > 12:
                lines.append(f"{prefix}     … {len(agents) - 12} more agents")
            for i, s in enumerate(shells[:12]):
                desc = getattr(s, "description", None) or ""
                lines.append(
                    f"{prefix}     shell[{i}] id={getattr(s, 'shell_id', '?')!r} "
                    f"desc={truncate(str(desc), 120)!r}"
                )
            if len(shells) > 12:
                lines.append(f"{prefix}     … {len(shells) - 12} more shells")
        return lines

    if et == SDKSessionEventType.SESSION_ERROR:
        msg = getattr(event.data, "message", None) or str(event.data)
        return [f"{prefix} session.error event_id={eid_s} message={truncate(str(msg), 500)!r}"]

    if et == SDKSessionEventType.SESSION_HANDOFF:
        return [f"{prefix} session.handoff event_id={eid_s}"]

    if et == SDKSessionEventType.TOOL_EXECUTION_START:
        tool = getattr(event.data, "tool_name", "?")
        cid = getattr(event.data, "tool_call_id", "")
        return [f"{prefix} tool.execution_start name={tool!r} call_id={cid!r}"]

    if et == SDKSessionEventType.TOOL_EXECUTION_COMPLETE:
        tool = getattr(event.data, "tool_name", "?")
        cid = getattr(event.data, "tool_call_id", "")
        ec = getattr(event.data, "exit_code", None)
        return [f"{prefix} tool.execution_complete name={tool!r} call_id={cid!r} exit_code={ec!r}"]

    if et == SDKSessionEventType.USER_INPUT_REQUESTED:
        return [
            f"{prefix} user_input.requested event_id={eid_s} "
            f"(session may be waiting for user — can block idle) "
            f"data={truncate(str(getattr(event.data, 'message', event.data)), 300)!r}"
        ]

    if et == SDKSessionEventType.PERMISSION_REQUESTED:
        info = permission_request_info_from_event_data(event.data)
        return [
            f"{prefix} permission.requested event_id={eid_s} "
            f"request_id={info.request_id!r} tool={info.tool_name!r} "
            f"call_id={info.tool_call_id!r}"
        ]

    if et == SDKSessionEventType.PERMISSION_COMPLETED:
        request_id = _event_str_attr(event.data, "request_id")
        kind = permission_completed_result_kind(event.data)
        return [
            f"{prefix} permission.completed event_id={eid_s} "
            f"request_id={request_id!r} kind={kind!r}"
        ]

    if et in (
        SDKSessionEventType.SUBAGENT_STARTED,
        SDKSessionEventType.SUBAGENT_COMPLETED,
        SDKSessionEventType.SUBAGENT_FAILED,
        SDKSessionEventType.SUBAGENT_SELECTED,
        SDKSessionEventType.SUBAGENT_DESELECTED,
    ):
        d = event.data
        bits = [f"{prefix} {et.value} event_id={eid_s}"]
        for attr in (
            "agent_id",
            "agentId",
            "agent_type",
            "agent_name",
            "agent_display_name",
            "name",
            "tool_call_id",
            "parent_tool_call_id",
            "duration_ms",
            "model",
            "total_tokens",
            "message",
            "error",
            "description",
        ):
            val = _event_attr(d, attr, None)
            if val is not None:
                bits.append(f"{prefix}   {attr}={truncate(str(val), 200)!r}")
        return bits

    if et == SDKSessionEventType.SESSION_TASK_COMPLETE:
        return [f"{prefix} session.task_complete event_id={eid_s}"]

    return [f"{prefix} event type={et.value} event_id={eid_s}"]


def write_benchmark_session_trace(
    bench_log: Callable[[str], None],
    event: Any,
) -> None:
    """Append trace lines from *event* to benchmark log.

    *bench_log* should write one line (caller typically appends a newline when writing to file).
    """
    for line in iter_benchmark_session_trace_lines(event):
        bench_log(line)
