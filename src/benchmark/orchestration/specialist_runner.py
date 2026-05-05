


#This class is responsible for handling the sessions created when a model runs a subagent tool call.
import asyncio
from pathlib import Path
from typing import Any, Callable, Optional, TypedDict, Awaitable

from src.benchmark.instructions.specialist_prompt import specialist_system_prompt
from src.models.config.config import ProviderConfig
from src.models.model_interface import SDKClientKind, SDKSession, SDKSessionEvent, SDKSessionEventType, SDKSessionPayload, SessionConfiguration, normalize_sdk_client_id
from src.models.model_manager import ModelManager

class SpecialistResponse(TypedDict):
    content: str
    error: Optional[str]

SpecialistRunner = Callable[[str, str], Awaitable[SpecialistResponse]]

class SpecialistRunnerFactory:
    client_id: str
    model_manager: Any
    model_id: str
    reasoning: Optional[str]
    provider_id: str
    provider_config: ProviderConfig | Any
    bench_log: Optional[ Callable[[str], None] ]
    skill_directories: list[str]
    logger: Callable[[str], None]
    workspace: Optional[Path]

    def __init__(self,
        client: SDKClientKind | str,
        model_manager: ModelManager | Any,
        event_log: Callable[[SDKSessionEvent], None],
        model_id: str,
        reasoning: Optional[str],
        provider_id: str,
        provider_config: ProviderConfig | Any,
        bench_log: Optional[ Callable[[str], None] ],
        skill_directories: list[str],
        logger: Callable[[str], None],
        workspace: Optional[Path]) -> None:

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

    def _session_idle_benchmark_turn_complete(self, event: SDKSessionEvent) -> bool:
        """Return True if ``session.idle`` means the user prompt is fully finished.

        Some SDKs complete ``send_and_wait`` on the *first* ``session.idle``.
        For tool-heavy benchmarks, idle may be emitted while background agents or
        shells are still listed on the payload; treating that as completion ends the
        turn too early (metrics + disconnect while work continues). Only treat idle
        as completion when no background tasks are reported, or both lists are empty.
        """
        
        if event.type != SDKSessionEventType.SESSION_IDLE.value:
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
        last_assistant_message: SDKSessionEvent

        def _dl(msg: str) -> None:
            if debug_log:
                debug_log(msg)

        def handler(event: SDKSessionEvent) -> None:
            nonlocal last_assistant_message, error_event
            if event.type == SDKSessionEventType.ASSISTANT_MESSAGE:
                last_assistant_message = event
            elif event.type == SDKSessionEventType.SESSION_IDLE:
                if self._session_idle_benchmark_turn_complete(event):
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
            _dl("[session] benchmark_turn: wait finished successfully")
            return None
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
   

    def get_runner(self) -> SpecialistRunner:
        async def _run(agent_name: str, prompt: str) -> SpecialistResponse:
            provider_payload = (
                self.provider_config
                if isinstance(self.provider_config, dict)
                else self.provider_config.to_dict()
            )
            session_cfg = SessionConfiguration(
                client=self.client_id,
                provider_id=self.provider_id,
                provider_config=provider_payload,
                model=self.model_id,
                streaming=True,
                permission_handler=self.model_manager.get_permission_handler(),
                system_prompt=specialist_system_prompt(agent_name),
                skill_directories=self.skill_directories,
                working_directory=self.workspace,
                excluded_tools=["task"],
            )
            if self.workspace is not None:
                session_cfg.set_config_directory(self.workspace / "agent")
            if self.bench_log is not None:
                self.model_manager.set_permission_logger(self.bench_log)

            if self.reasoning:
                session_cfg.reasoning_effort = self.reasoning

            response_parts: list[str] = []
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
                    self.event_log(event)

                session.on(_on_event)
                await self._send_prompt_and_wait_benchmark_turn(
                    session,
                    {"prompt": prompt, "timeout": 600},
                )
                response: SpecialistResponse = {"content": "".join(response_parts).strip(), "error": None}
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
