# This class is responsible for handling the sessions created when a model runs a subagent tool call.
import asyncio
from pathlib import Path
from typing import Any, Callable, Optional, TypedDict, Awaitable

from rich.markup import escape

from src.benchmark.instructions.specialist_prompt import specialist_system_prompt
from src.benchmark.orchestration.benchmark_format import (
    format_permission_denial,
    format_tool_result,
    format_tool_start,
    parse_tool_args,
    permission_denial_from_completed_event_data,
    permission_denial_from_tool_completion_data,
    permission_request_info_from_event_data,
    truncate,
)
from src.models.config.config import ProviderConfig
from src.models.model_interface import (
    MCPLocalServerConfig,
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
)
from src.models.model_manager import ModelManager
from src.utils.client_id import SDKClientKind, normalize_sdk_client_id



class SpecialistResponse(TypedDict):
    content: str
    error: Optional[str]


SpecialistRunner = Callable[[str, str], Awaitable[SpecialistResponse]]


def _event_type_value(event: SDKSessionEvent) -> str:
    raw_type = getattr(event, "type", "")
    return str(getattr(raw_type, "value", raw_type))


def _event_content(event: SDKSessionEvent, *attrs: str) -> str:
    data: Any = getattr(event, "data", None)
    for attr in attrs:
        value = getattr(data, attr, None)
        if value:
            return str(value)
    return ""


class _SpecialistVisibleEventLog:
    """Render sub-session events into the same user-facing shapes as benchmark turns."""

    def __init__(self, emit: Callable[[str], None]) -> None:
        self.emit = emit
        self.tool_names: dict[str, str] = {}
        self.pending_writes: dict[str, str] = {}
        self.pending_edits: dict[str, dict[str, str]] = {}
        self.permission_request_tool_call_ids: dict[str, str] = {}
        self.permission_request_tool_names: dict[str, str] = {}
        self.denied_tool_calls: dict[str, object] = {}
        self.displayed_permission_denials: set[str] = set()
        self.reasoning_parts: list[str] = []
        self.response_parts: list[str] = []
        self.saw_reasoning_delta = False
        self.saw_response_delta = False
        self._block_seq = 0
        self._reasoning_block_id: str | None = None
        self._response_block_id: str | None = None

    @staticmethod
    def _data_attr(data: Any, name: str, default: Any = None) -> Any:
        if data is None:
            return default
        if isinstance(data, dict):
            return data.get(name, default)
        return getattr(data, name, default)

    @staticmethod
    def _result_content(data: Any) -> str:
        result = _SpecialistVisibleEventLog._data_attr(data, "result", None)
        content = _SpecialistVisibleEventLog._data_attr(result, "content", None)
        return str(content) if content else ""

    def _next_block_id(self, prefix: str) -> str:
        self._block_seq += 1
        return f"{prefix}:{self._block_seq}"

    def _update_live_block(self, block_id: str, rich_markup: str) -> None:
        updater = getattr(self.emit, "update_block", None)
        if callable(updater):
            updater(block_id, rich_markup)

    def _finalize_live_block(self, block_id: str | None, rich_markup: str) -> bool:
        if not block_id:
            return False
        finalizer = getattr(self.emit, "finalize_block", None)
        if callable(finalizer):
            finalizer(block_id, rich_markup)
            return True
        updater = getattr(self.emit, "update_block", None)
        if callable(updater):
            updater(block_id, rich_markup)
            return True
        return False

    def _reasoning_markup(self, text: str) -> str:
        return (
            "\n[bold magenta]Thinking:[/bold magenta] "
            f"[dim]{escape(truncate(text, 2400))}[/dim]"
        )

    def _response_markup(self, text: str) -> str:
        return f"\n[bold green]Agent:[/bold green]\n{escape(truncate(text, 2400))}"

    def _update_reasoning_live(self) -> None:
        text = "".join(self.reasoning_parts).strip()
        if not text:
            return
        if self._reasoning_block_id is None:
            self._reasoning_block_id = self._next_block_id("reasoning")
        self._update_live_block(self._reasoning_block_id, self._reasoning_markup(text))

    def _update_response_live(self) -> None:
        text = "".join(self.response_parts).strip()
        if not text:
            return
        if self._response_block_id is None:
            self._response_block_id = self._next_block_id("response")
        self._update_live_block(self._response_block_id, self._response_markup(text))

    def _flush_reasoning(self) -> None:
        text = "".join(self.reasoning_parts).strip()
        self.reasoning_parts = []
        self.saw_reasoning_delta = False
        block_id = self._reasoning_block_id
        self._reasoning_block_id = None
        if not text:
            return
        markup = self._reasoning_markup(text)
        if not self._finalize_live_block(block_id, markup):
            self.emit(markup)

    def _flush_response(self) -> None:
        text = "".join(self.response_parts).strip()
        self.response_parts = []
        self.saw_response_delta = False
        block_id = self._response_block_id
        self._response_block_id = None
        if not text:
            return
        markup = self._response_markup(text)
        if not self._finalize_live_block(block_id, markup):
            self.emit(markup)

    def _flush_assistant_blocks(self) -> None:
        self._flush_reasoning()
        self._flush_response()

    def _discard_pending_tool_preview(self, call_id: str) -> None:
        if not call_id:
            return
        self.pending_writes.pop(call_id, None)
        self.pending_edits.pop(call_id, None)

    def _show_permission_denial(self, denial: Any) -> None:
        call_id = getattr(denial, "tool_call_id", "")
        if call_id:
            self.denied_tool_calls[call_id] = denial
            self._discard_pending_tool_preview(call_id)
            if call_id in self.displayed_permission_denials:
                return
            self.displayed_permission_denials.add(call_id)
        tool_name = getattr(denial, "tool_name", "") or self.tool_names.get(call_id, "tool")
        self.emit(format_permission_denial(tool_name, denial))

    def __call__(self, event: SDKSessionEvent) -> None:
        event_type = _event_type_value(event)
        data = getattr(event, "data", None)

        if event_type in (
            SDKSessionEventType.ASSISTANT_REASONING_DELTA.value,
            SDKSessionEventType.ASSISTANT_REASONING.value,
        ):
            text = _event_content(event, "delta_content", "reasoning_text", "content")
            if event_type == SDKSessionEventType.ASSISTANT_REASONING_DELTA.value and text:
                self.saw_reasoning_delta = True
                self.reasoning_parts.append(text)
                self._update_reasoning_live()
            elif text and not self.saw_reasoning_delta and not self.reasoning_parts:
                self.reasoning_parts.append(text)
                self._update_reasoning_live()
            return

        if event_type in (
            SDKSessionEventType.ASSISTANT_MESSAGE_DELTA.value,
            SDKSessionEventType.ASSISTANT_MESSAGE.value,
        ):
            text = _event_content(event, "delta_content", "content")
            if event_type == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA.value and text:
                self.saw_response_delta = True
                self.response_parts.append(text)
                self._update_response_live()
            elif text and not self.saw_response_delta and not self.response_parts:
                self.response_parts.append(text)
                self._update_response_live()
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_START.value:
            self._flush_assistant_blocks()
            tool_name = self._data_attr(data, "tool_name", "?") or "?"
            call_id = self._data_attr(data, "tool_call_id", "") or ""
            if call_id:
                self.tool_names[call_id] = tool_name
            args = self._data_attr(data, "arguments", None)
            args_dict = parse_tool_args(args)
            if tool_name == "write_file" and call_id:
                content = args_dict.get("content", "")
                if content:
                    self.pending_writes[call_id] = content
            if tool_name == "edit" and call_id:
                self.pending_edits[call_id] = {
                    "old_str": args_dict.get("old_str", ""),
                    "new_str": args_dict.get("new_str", ""),
                }
            self.emit(format_tool_start(tool_name, args))
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_COMPLETE.value:
            call_id = self._data_attr(data, "tool_call_id", "") or ""
            tool_name = (
                self._data_attr(data, "tool_name", None)
                or self.tool_names.get(call_id, "tool")
            )
            if call_id:
                denial = self.denied_tool_calls.pop(call_id, None)
                if denial is not None:
                    self._discard_pending_tool_preview(call_id)
                    self.displayed_permission_denials.discard(call_id)
                    return
            completion_denial = permission_denial_from_tool_completion_data(
                data,
                tool_name=tool_name,
                tool_call_id=call_id,
            )
            if completion_denial is not None:
                self._show_permission_denial(completion_denial)
                return
            if tool_name in ("report_intent", "sql", "read_file"):
                return
            result_text = self._result_content(data)
            self.emit(
                format_tool_result(
                    tool_name,
                    result_text,
                    written_content=self.pending_writes.pop(call_id, ""),
                    edit_info=self.pending_edits.pop(call_id, {}),
                )
            )
            return

        if event_type == SDKSessionEventType.PERMISSION_REQUESTED.value:
            info = permission_request_info_from_event_data(data)
            if info.request_id and info.tool_call_id:
                self.permission_request_tool_call_ids[info.request_id] = info.tool_call_id
            if info.request_id and info.tool_name:
                self.permission_request_tool_names[info.request_id] = info.tool_name
            if info.tool_call_id and info.tool_name:
                self.tool_names.setdefault(info.tool_call_id, info.tool_name)
            return

        if event_type == SDKSessionEventType.PERMISSION_COMPLETED.value:
            denial = permission_denial_from_completed_event_data(
                data,
                request_tool_call_ids=self.permission_request_tool_call_ids,
                request_tool_names=self.permission_request_tool_names,
                tool_names=self.tool_names,
            )
            if denial is not None:
                self._show_permission_denial(denial)
            request_id = self._data_attr(data, "request_id", "") or ""
            if request_id:
                self.permission_request_tool_call_ids.pop(request_id, None)
                self.permission_request_tool_names.pop(request_id, None)
            return

        if event_type == SDKSessionEventType.TOOL_EXECUTION_PROGRESS.value:
            tool_name = self._data_attr(data, "tool_name", "?") or "?"
            progress = self._data_attr(data, "progress_message", "") or ""
            if progress:
                self.emit(f"[dim]tool {escape(str(tool_name))}: {escape(str(progress))}[/dim]")
            return

        if event_type == SDKSessionEventType.SESSION_ERROR.value:
            message = self._data_attr(data, "message", "") or "Unknown error"
            err_type = self._data_attr(data, "error_type", "") or ""
            label = f"[bold red]Error:[/bold red] {escape(str(message))}"
            if err_type:
                label += f" [dim]({escape(str(err_type))})[/dim]"
            self.emit(label)
            return

        if event_type == SDKSessionEventType.SESSION_WARNING.value:
            message = self._data_attr(data, "message", "") or str(data)
            self.emit(f"[bold yellow]Warning:[/bold yellow] {escape(str(message))}")
            return

        if event_type == SDKSessionEventType.SESSION_COMPACTION_START.value:
            self.emit("[dim]Context compaction starting...[/dim]")
            return

        if event_type == SDKSessionEventType.SESSION_COMPACTION_COMPLETE.value:
            pre = self._data_attr(data, "pre_compaction_tokens", "?")
            post = self._data_attr(data, "post_compaction_tokens", "?")
            self.emit(
                f"[dim]Context compacted: {escape(str(pre))} -> {escape(str(post))} tokens[/dim]"
            )
            return

        if event_type in (
            SDKSessionEventType.ASSISTANT_TURN_START.value,
            SDKSessionEventType.ASSISTANT_TURN_END.value,
            SDKSessionEventType.SESSION_IDLE.value,
        ):
            self._flush_assistant_blocks()
            return


class SpecialistRunnerFactory:
    client_id: str
    model_manager: ModelManager
    model_id: str
    reasoning: Optional[str]
    provider_id: str
    provider_config: ProviderConfig
    bench_log: Optional[Callable[[str], None]]
    skill_directories: list[str]
    logger: Callable[[str], None]
    workspace: Optional[Path]
    subagent_log_factory: Callable[[str], Callable[[str], None]] | None
    skill_names: list[str]

    def __init__(
        self,
        client: SDKClientKind | str,
        model_manager: ModelManager,
        event_log: Callable[[SDKSessionEvent], None],
        model_id: str,
        reasoning: Optional[str],
        provider_id: str,
        provider_config: ProviderConfig,
        bench_log: Optional[Callable[[str], None]],
        skill_directories: list[str],
        logger: Callable[[str], None],
        workspace: Optional[Path],
        skill_names: list[str] = [],
        subagent_log_factory: Callable[[str], Callable[[str], None]] | None = None,
    ) -> None:
        """Factory matching the benchmark TUI specialist-runner behavior.

        *bench_log*: optional sink for the same ``[session] …`` trace lines as the main
        benchmark (e.g. ``benchmark.log`` in CLI batch runs).
        """
        self.client_id = normalize_sdk_client_id(client)
        self.model_manager = model_manager
        self.event_log = event_log
        self.event_log
        self.model_id = model_id
        self.reasoning = reasoning
        self.provider_id = provider_id
        self.provider_config = provider_config
        self.bench_log = bench_log
        self.skill_directories = skill_directories
        self.logger = logger
        self.workspace = workspace
        self.skill_names = skill_names
        self.subagent_log_factory = subagent_log_factory

    def _session_idle_benchmark_turn_complete(self, event: SDKSessionEvent) -> bool:
        """Return True if ``session.idle`` means the user prompt is fully finished.

        Some SDKs complete ``send_and_wait`` on the *first* ``session.idle``.
        For tool-heavy benchmarks, idle may be emitted while background agents or
        shells are still listed on the payload; treating that as completion ends the
        turn too early (metrics + disconnect while work continues). Only treat idle
        as completion when no background tasks are reported, or both lists are empty.
        """

        if _event_type_value(event) != SDKSessionEventType.SESSION_IDLE.value:
            return False
        data = event.data
        background_tasks = getattr(data, "background_tasks", None)
        if background_tasks is None:
            return True
        agents: list[str] = getattr(background_tasks, "agents", None) or []
        shells: list[str] = getattr(background_tasks, "shells", None) or []
        return len(agents) == 0 and len(shells) == 0

    async def _send_prompt_and_wait_benchmark_turn(
        self,
        session: SDKSession,
        options: SDKSessionPayload,
        debug_log: Callable[[str], None] | None = None,
    ) -> Optional[SDKSessionEvent]:
        """Send a prompt and wait until ``session.idle`` indicates no background work.

        Uses the SDK-agnostic session interface but ignores intermediate idle events
        that still carry background agents or shells.

        *debug_log*: optional one-line sink (e.g. benchmark.log) for turn-wait diagnostics.
        """
        effective_timeout = options.get("timeout", 60.0)
        idle_event = asyncio.Event()
        error_event: Exception | None = None
        last_assistant_message: SDKSessionEvent | None = None

        def _dl(msg: str) -> None:
            if debug_log:
                debug_log(msg)

        def handler(event: SDKSessionEvent) -> None:
            nonlocal last_assistant_message, error_event
            event_type = _event_type_value(event)
            if event_type == SDKSessionEventType.ASSISTANT_MESSAGE.value:
                last_assistant_message = event
            elif event_type == SDKSessionEventType.SESSION_IDLE.value:
                if self._session_idle_benchmark_turn_complete(event):
                    _dl("[session] benchmark_turn: terminal session.idle — unblocking wait")
                    idle_event.set()
                else:
                    _dl(
                        "[session] benchmark_turn: non-terminal session.idle "
                        "(background work still reported; continuing to wait)"
                    )
            elif event_type == SDKSessionEventType.SESSION_ERROR.value:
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
            if error_event is not None:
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

    def build_runner(self) -> SpecialistRunner:
        async def _run(agent_name: str, prompt: str) -> SpecialistResponse:
            # Build MCP server config when the workspace has a proofs/ directory
            # (needed for lean-lsp-mcp tools used by lean-evaluation subagents).
            mcp_servers: dict[str, MCPLocalServerConfig] = {}
            lean_tool_names: list[str] = []
            if self.workspace is not None and (self.workspace / "proofs").is_dir():
                from src.benchmark.orchestration.benchmark_session import aeneas_mcp_server

                mcp_servers = aeneas_mcp_server("aeneas", self.workspace / "proofs")
                for server_prefix, server_cfg in (mcp_servers.items()):
                    for tool_name in server_cfg.get("tools", []):
                        lean_tool_names.append(server_prefix+"-"+tool_name)

            session_cfg = SessionConfiguration(
                client=self.client_id,
                provider_id=self.provider_id,
                provider_config=self.provider_config,
                model=self.model_id,
                streaming=True,
                permission_handler=self.model_manager.get_permission_handler(),
                system_prompt=specialist_system_prompt(agent_name),
                skill_directories=self.skill_directories,
                working_directory=self.workspace,
                skills=self.skill_names,
                mcp_servers=mcp_servers if mcp_servers else None,
                available_tools=lean_tool_names,
            )
            if self.bench_log is not None:
                self.model_manager.set_permission_logger(self.bench_log)

            if self.reasoning:
                session_cfg.reasoning_effort = self.reasoning

            response_parts: list[str] = []
            saw_streaming_content = False
            subagent_log = (
                self.subagent_log_factory(f"Subagent {agent_name}")
                if self.subagent_log_factory is not None
                else None
            )
            visible_event_log = (
                _SpecialistVisibleEventLog(subagent_log)
                if subagent_log is not None
                else None
            )
            session = None
            client_handle = self.model_manager.get_client(self.client_id)
            try:
                session = await client_handle.create_session(session_cfg)
                if session is None:
                    session = client_handle.get_session()
                if session is None:
                    raise RuntimeError("Failed to create specialist session")

                self.logger(
                    "[session] specialist sub-session "
                    f"agent={agent_name!r} session_id={getattr(session, 'session_id', None)!r} "
                    f"workspace_path={getattr(session, 'workspace_path', None)!r}"
                )
                def _on_event(event: SDKSessionEvent) -> None:
                    nonlocal saw_streaming_content
                    self.event_log(event)
                    if visible_event_log is not None:
                        visible_event_log(event)
                    event_type = _event_type_value(event)
                    if event_type == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA.value:
                        delta = _event_content(event, "delta_content", "content")
                        if delta:
                            saw_streaming_content = True
                            response_parts.append(delta)
                    elif (
                        event_type == SDKSessionEventType.ASSISTANT_MESSAGE.value
                        and not saw_streaming_content
                    ):
                        content = _event_content(event, "content")
                        if content:
                            response_parts.append(content)

                session.on(_on_event)
                await self._send_prompt_and_wait_benchmark_turn(
                    session,
                    {"prompt": prompt, "timeout": 600},
                )
                response: SpecialistResponse = {
                    "content": "".join(response_parts).strip(),
                    "error": None,
                }
                return response
            except Exception as exc:
                return {"content": "", "error": str(exc)}
            finally:
                if session is not None:
                    try:
                        await session.abort()
                    except Exception:
                        pass

        return _run
