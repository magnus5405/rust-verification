"""Unit and integration tests for model interfaces and adapter classes."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, cast
import uuid

from copilot import CopilotSession, ModelCapabilitiesOverride, ModelLimitsOverride
from copilot.generated.session_events import Data
from copilot.generated.session_events import PermissionRequest
from copilot.generated.session_events import PermissionRequestKind
from copilot.generated.session_events import SessionEvent as CopilotSessionEvent
from copilot.generated.session_events import SessionEventType as CopilotSessionEventType
import pytest

from src.benchmark.pipeline import Pipeline
from src.models.adapters import (
    ClientLoader,
    CopilotRequestHandler,
    _CopilotClientAdapterImpl,
    _CopilotSessionAdapterImpl,
    _adapt_copilot_session_event,
)
from src.models.request_handler import StateAwareToolRequestHandler
from src.models.model_interface import (
    MCPLocalServerConfig,
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
    SubagentConfiguration,
    ToolFactoryInterface,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.utils.client_id import SDKClientKind


class DummyToolFactory(ToolFactoryInterface[str, dict[str, int]]):
    """Simple tool factory double used by SDKClient tests."""

    def create_tools(
        self,
        workspace: Path,
        on_output: Any | None = None,
    ) -> tuple[list[str], dict[str, int]]:
        del workspace, on_output
        return ["dummy_tool"], {"counter": 1}


class DummySession(SDKSession):
    """Concrete SDKSession test double."""

    def __init__(self) -> None:
        self._handlers: list[Callable[[SDKSessionEvent], None]] = []
        self.sent_messages: list[str] = []
        self.sent_only_payloads: list[SDKSessionPayload] = []
        self.sent_payloads: list[SDKSessionPayload] = []
        self.abort_calls = 0

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        self._handlers.append(handler)

        def _unsubscribe() -> None:
            self._handlers.remove(handler)

        return _unsubscribe

    async def send_message(self, message: str) -> None:
        self.sent_messages.append(message)

    async def send(self, payload: SDKSessionPayload) -> None:
        self.sent_only_payloads.append(payload)

    async def receive_message(self) -> str:
        return "ok"

    async def abort(self) -> None:
        self.abort_calls += 1

    async def send_and_wait(
        self,
        payload: SDKSessionPayload,
    ) -> None:
        self.sent_payloads.append(payload)


class DummyClient(SDKClient):
    """Concrete SDKClient test double."""

    def __init__(self, model_name: str, config: dict[str, Any] | None = None):
        super().__init__(model_name=model_name, config=config)
        self._session: SDKSession | None = None

    def get_token_usage(self) -> dict[str, int]:
        return {"input_tokens": 10, "output_tokens": 7}

    def get_tool_factory(self) -> DummyToolFactory:
        return DummyToolFactory()

    async def create_session(self, session_cfg: Any) -> SDKSession:
        del session_cfg
        self._session = DummySession()
        return self._session

    async def stop_session(self) -> None:
        if self._session is not None:
            await self._session.abort()
        self._session = None

    def get_session(self) -> SDKSession | None:
        return self._session


class DummyRequestHandler(ToolRequestHandler):
    """Request handler test double for adapter-level tests."""

    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        result.rules = []
        result.feedback = "ok"
        result.message = ""
        result.path = "/"
        return result


class FakeCopilotSession(CopilotSession):
    """Minimal fake with Copilot session behavior used by adapter tests."""

    def __init__(
        self,
        return_unsubscribe: bool = True,
        session_id: str = "fake-copilot-session",
        workspace_path: Path | None = None,
    ) -> None:
        self.session_id = session_id
        self.workspace_path = workspace_path
        self._return_unsubscribe = return_unsubscribe
        self._callbacks: list[Any] = []
        self.send_only_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        self.send_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        self.abort_calls = 0

    def on(self, callback: Callable[[Any], None]) -> Callable[[], None]:
        self._callbacks.append(callback)
        if not self._return_unsubscribe:
            return lambda: None

        def _unsubscribe() -> None:
            self._callbacks.remove(callback)

        return _unsubscribe

    async def send(
        self,
        prompt: str,
        *,
        attachments: Any = None,
        mode: Any = None,
        request_headers: dict[str, str] | None = None,
    ) -> str:
        kwargs: dict[str, Any] = {}
        if attachments is not None:
            kwargs["attachments"] = attachments
        if mode is not None:
            kwargs["mode"] = mode
        if request_headers is not None:
            kwargs["request_headers"] = request_headers
        self.send_only_calls.append(((prompt,), kwargs))
        return "fake-message-id"

    async def send_and_wait(
        self,
        prompt: str,
        *,
        attachments: Any = None,
        mode: Any = None,
        request_headers: dict[str, str] | None = None,
        timeout: float = 60.0,
    ) -> Any | None:
        kwargs: dict[str, Any] = {"timeout": timeout}
        if attachments is not None:
            kwargs["attachments"] = attachments
        if mode is not None:
            kwargs["mode"] = mode
        if request_headers is not None:
            kwargs["request_headers"] = request_headers
        self.send_calls.append(((prompt,), kwargs))
        return None

    async def abort(self) -> None:
        self.abort_calls += 1

    def emit(self, event: Any) -> None:
        for callback in list(self._callbacks):
            callback(event)


class FakeCopilotImpl:
    """Minimal fake with Copilot client behavior used by adapter tests."""

    def __init__(self) -> None:
        self.model_name = "copilot-fake"
        self.config = {"temperature": 0}
        self.create_calls: list[dict[str, Any]] = []
        self.created_session: FakeCopilotSession | None = None

    def get_token_usage(self) -> dict[str, int]:
        return {"input_tokens": 3, "output_tokens": 2}

    async def create_session(self, config: dict[str, Any]) -> FakeCopilotSession:
        self.create_calls.append(config)
        self.created_session = FakeCopilotSession(workspace_path=config.get("working_directory"))
        return self.created_session


def test_sdkclient_abstract_contract_enforced() -> None:
    """SDKClient should remain abstract until all methods are implemented."""

    class IncompleteClient(SDKClient):
        pass

    with pytest.raises(TypeError):
        IncompleteClient("model")  # type: ignore[abstract]


@pytest.mark.asyncio
async def test_sdkclient_test_double_exposes_expected_state() -> None:
    """Concrete SDKClient doubles should support model/config/session lifecycle."""
    client = DummyClient("demo", {"k": "v"})

    assert client.model_name == "demo"
    assert client.config == {"k": "v"}
    assert client.get_token_usage()["input_tokens"] == 10
    assert isinstance(client.get_tool_factory(), DummyToolFactory)

    await client.create_session(SimpleNamespace())
    assert isinstance(client.get_session(), DummySession)

    await client.stop_session()
    assert client.get_session() is None


def test_sdksession_abstract_contract_enforced() -> None:
    """SDKSession should remain abstract until all methods are implemented."""

    class IncompleteSession(SDKSession):
        pass

    with pytest.raises(TypeError):
        IncompleteSession()  # type: ignore[abstract]


@pytest.mark.asyncio
async def test_sdksession_test_double_supports_send_and_wait() -> None:
    """Concrete SDKSession doubles should support callback, send, and receive APIs."""
    session = DummySession()
    received: list[SDKSessionEvent] = []

    unsubscribe = session.on(received.append)
    await session.send_message("hello")
    await session.send({"prompt": "hello-0", "timeout": 60})
    await session.send_and_wait({"prompt": "hello", "timeout": 2400})
    await session.abort()

    assert session.sent_messages == ["hello"]
    assert session.sent_only_payloads == [{"prompt": "hello-0", "timeout": 60}]
    assert session.sent_payloads == [({"prompt": "hello", "timeout": 2400})]
    assert session.abort_calls == 1
    assert await session.receive_message() == "ok"

    unsubscribe()


def test_session_configuration_normalizes_sdk_client_kinds() -> None:
    """SessionConfiguration should accept enum-backed and legacy enum-string ids."""
    cfg_from_enum = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        client=SDKClientKind.COPILOT_CLIENT,
    )
    cfg_from_string = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        client="SDKClientKind.COPILOT_CLIENT",
    )

    assert cfg_from_enum.get_client_id() == "copilot"
    assert cfg_from_string.get_client_id() == "copilot"


def test_session_configuration_retains_mcp_server_configs() -> None:
    mcp_local_cfg: MCPLocalServerConfig = {
        "tools": ["*"],
        "command": "uvx",
        "args": ["lean-lsp-mcp"],
    }
    cfg = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        mcp_servers={"lean-lsp": mcp_local_cfg},
    )

    assert cfg.get_mcp_servers() == {"lean-lsp": mcp_local_cfg}


def test_sdksession_event_type_values_are_string_backed() -> None:
    """Event type enum values should be stable and string-backed."""
    assert SDKSessionEventType.ASSISTANT_USAGE.value == "assistant.usage"
    assert SDKSessionEventType.SESSION_IDLE.value == "session.idle"


def test_sdksession_event_is_frozen_dataclass() -> None:
    """SDKSessionEvent should be immutable once created."""
    event = SDKSessionEvent(type=SDKSessionEventType.ASSISTANT_USAGE, data={"tokens": 2})

    assert event.type is SDKSessionEventType.ASSISTANT_USAGE
    assert event.data == {"tokens": 2}

    with pytest.raises(AttributeError):
        event.type = SDKSessionEventType.SESSION_IDLE  # type: ignore[misc]


def test_adapt_copilot_session_event_maps_known_type() -> None:
    """Copilot event adapter should map known event types to SDKSessionEvent."""
    event = CopilotSessionEvent(
        id=uuid.UUID("12345678-1234-5678-1234-567812345678"),
        timestamp=datetime.now(),
        type=CopilotSessionEventType.ASSISTANT_MESSAGE_DELTA,
        data=Data()
    )

    adapted = _adapt_copilot_session_event(cast(Any, event))

    assert adapted is not None
    assert adapted.type is SDKSessionEventType.ASSISTANT_MESSAGE_DELTA


def _pipeline_permission_handler(
    tmp_path: Path,
    pipeline_name: str = "mock_pipeline",
) -> tuple[StateAwareToolRequestHandler, Pipeline]:
    pipeline = Pipeline.load(pipeline_name, tmp_path)
    return StateAwareToolRequestHandler(lambda _msg: None, pipeline, tmp_path), pipeline


def test_copilot_permission_handler_rejects_native_read_outside_workspace(
    tmp_path: Path,
) -> None:
    handler, _ = _pipeline_permission_handler(tmp_path)
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.READ,
            path="/workspaces/rust-verification/src/lib.rs",
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"


def test_copilot_permission_handler_extracts_native_write_file_name(
    tmp_path: Path,
) -> None:
    handler, _ = _pipeline_permission_handler(tmp_path)
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.WRITE,
            file_name=str(tmp_path / "Cargo.toml"),
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"


def test_copilot_permission_handler_validates_possible_paths(tmp_path: Path) -> None:
    handler, _ = _pipeline_permission_handler(tmp_path)
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.READ,
            possible_paths=[str(tmp_path / "src" / "lib.rs"), "/etc/passwd"],
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"


def test_copilot_permission_handler_extracts_custom_tool_args_path(
    tmp_path: Path,
) -> None:
    handler, _ = _pipeline_permission_handler(tmp_path)
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.CUSTOM_TOOL,
            tool_name="write_file",
            args={"path": "../../README.md", "content": "x"},
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"


def test_copilot_permission_handler_approves_recoverable_stage_write_denial(
    tmp_path: Path,
) -> None:
    handler, _ = _pipeline_permission_handler(tmp_path)
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.CUSTOM_TOOL,
            tool_name="write_file",
            args={"path": "tests/foo.rs", "content": "x"},
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"


def test_copilot_permission_handler_rejects_native_write_to_src_lib_rs(
    tmp_path: Path,
) -> None:
    handler, pipeline = _pipeline_permission_handler(tmp_path, "rust_code_hax")
    pipeline.change_task(4)
    assert pipeline.current_stage_name() == "hax_annotation_and_toolchain"
    adapter = CopilotRequestHandler(handler, lambda _msg: None)

    result = adapter(
        PermissionRequest(
            kind=PermissionRequestKind.WRITE,
            file_name=str(tmp_path / "src" / "lib.rs"),
            tool_call_id="call-1",
        ),
        {},
    )

    assert result.kind == "reject"



def test_copilot_session_adapter_on_forwards_and_unsubscribes() -> None:
    """Session adapter should forward adapted events and honor unsubscribe."""
    fake_session = FakeCopilotSession()
    adapter = _CopilotSessionAdapterImpl(fake_session)
    seen: list[SDKSessionEvent] = []

    unsubscribe = adapter.on(seen.append)
    fake_session.emit(
        SimpleNamespace(type=SimpleNamespace(value="assistant_usage"), data=SimpleNamespace())
    )
    assert len(seen) == 1
    assert seen[0].type is SDKSessionEventType.ASSISTANT_USAGE

    unsubscribe()
    fake_session.emit(
        SimpleNamespace(type=SimpleNamespace(value="assistant_usage"), data=SimpleNamespace())
    )
    assert len(seen) == 1


def test_copilot_session_adapter_on_returns_noop_when_underlying_unsubscribe_missing() -> None:
    """Session adapter should always return a callable unsubscribe function."""
    fake_session = FakeCopilotSession(return_unsubscribe=False)
    adapter = _CopilotSessionAdapterImpl(fake_session)

    unsubscribe = adapter.on(lambda _event: None)

    assert callable(unsubscribe)
    unsubscribe()



@pytest.mark.asyncio
async def test_copilot_client_adapter_session_lifecycle() -> None:
    """Client adapter should create/store/clear wrapped sessions consistently."""
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )

    assert adapter.get_session() is None
    tool_factory = adapter.get_tool_factory()
    assert tool_factory is None
    assert adapter.get_token_usage() == {"input_tokens": 3, "output_tokens": 2}

    cfg = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        system_prompt="sys",
        user_prompt="user",
    )
    cfg.set_config_directory(Path("/tmp/bench/agent"))
    cfg.set_working_directory(Path("/tmp/bench"))
    await adapter.create_session(cfg)

    wrapped_session = adapter.get_session()
    assert isinstance(wrapped_session, _CopilotSessionAdapterImpl)
    assert wrapped_session.session_id == "fake-copilot-session"
    assert wrapped_session.workspace_path == Path("/tmp/bench")
    assert fake_impl.create_calls[0]["working_directory"] == "/tmp/bench"
    assert fake_impl.create_calls[0]["system_message"] == {
        "mode": "replace",
        "content": "sys",
    }
    assert "custom_agents" not in fake_impl.create_calls[0]
    assert "reasoning_effort" not in fake_impl.create_calls[0]
    assert fake_impl.created_session is not None
    assert fake_impl.created_session.send_only_calls == []

    await adapter.stop_session()
    assert fake_impl.created_session is not None
    assert fake_impl.created_session.abort_calls == 1
    assert adapter.get_session() is None


@pytest.mark.asyncio
async def test_copilot_client_adapter_includes_reasoning_effort_when_explicit() -> None:
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )

    cfg = SimpleNamespace(
        system_prompt="sys",
        user_prompt="user",
        agent_name="agent",
        reasoning_effort="xhigh",
        provider_config=None,
    )
    await adapter.create_session(cast(SessionConfiguration, cfg))

    assert fake_impl.create_calls[0]["reasoning_effort"] == "xhigh"


@pytest.mark.asyncio
async def test_copilot_client_adapter_forwards_sdk_03_agent_controls() -> None:
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )

    cfg = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        streaming=True,
        subagent_configurations=[
            SubagentConfiguration(
                client="rust-test-writer",
                streaming=True,
                tools=["read_file", "write_file"],
                user_prompt="write unit tests",
                skills=["rust-test-writer"],
                description="Writes unit tests.",
            )
        ],
        default_agent_excluded_tools=["subagent_write_rust_tests"],
        include_sub_agent_streaming_events=True,
    )

    await adapter.create_session(cfg)

    forwarded = fake_impl.create_calls[0]
    assert forwarded["include_sub_agent_streaming_events"] is True
    assert forwarded["default_agent"] == {
        "excluded_tools": ["subagent_write_rust_tests"]
    }
    custom_agent = forwarded["custom_agents"][0]
    assert custom_agent["name"] == "rust-test-writer"
    assert custom_agent["description"] == "Writes unit tests."
    assert custom_agent["skills"] == ["rust-test-writer"]


@pytest.mark.asyncio
async def test_copilot_client_adapter_forwards_custom_provider_config() -> None:
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )

    provider_config = {
        "type": "openai",
        "wire_api": "completions",
        "base_url": "http://100.90.196.94:11434/v1",
    }
    cfg = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        client="copilot",
        provider_id="ollama",
        provider_config=provider_config,
        model="gpt-oss:20b",
        streaming=True,
    )

    await adapter.create_session(cfg)

    forwarded = fake_impl.create_calls[0]
    assert forwarded["provider"] == provider_config
    assert forwarded["model"] == "gpt-oss:20b"
    assert forwarded["_provider_kind"] == "ollama"


@pytest.mark.asyncio
async def test_copilot_client_adapter_forwards_model_capabilities() -> None:
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )
    capabilities = ModelCapabilitiesOverride(
        limits=ModelLimitsOverride(max_context_window_tokens=1_048_576)
    )
    cfg = SessionConfiguration(
        permission_handler=DummyRequestHandler(),
        client="copilot",
        model="deepseek-v4-pro:cloud",
        model_capabilities=capabilities,
    )

    await adapter.create_session(cfg)

    assert fake_impl.create_calls[0]["model_capabilities"] is capabilities


@pytest.mark.asyncio
async def test_copilot_client_adapter_adapts_local_mcp_server_config() -> None:
    fake_impl = FakeCopilotImpl()
    adapter = _CopilotClientAdapterImpl(
        cast(Any, fake_impl),
        permission_handler="allow-all",
    )

    cfg = SimpleNamespace(
        system_prompt="sys",
        user_prompt="user",
        agent_name="agent",
        provider_config=None,
        mcp_servers={
            "lean-lsp": {
                "tools": ["*"],
                "command": "uvx",
                "args": ["lean-lsp-mcp"],
                "timeout": 30_000,
            }
        },
    )
    await adapter.create_session(cast(SessionConfiguration, cfg))

    assert "mcp_servers" in fake_impl.create_calls[0]
    assert fake_impl.create_calls[0]["mcp_servers"] == {
        "lean-lsp": {
            "tools": ["*"],
            "command": "uvx",
            "args": ["lean-lsp-mcp"],
            "timeout": 30_000,
        }
    }


@pytest.mark.asyncio
async def test_copilot_client_adapter_rejects_session_without_session_id() -> None:
    class MissingMetadataImpl(FakeCopilotImpl):
        async def create_session(self, config: dict[str, Any]) -> Any:
            self.create_calls.append(config)
            return SimpleNamespace(workspace_path="/tmp/bench")

    adapter = _CopilotClientAdapterImpl(
        cast(Any, MissingMetadataImpl()),
        permission_handler="allow-all",
    )

    cfg = SessionConfiguration(permission_handler=DummyRequestHandler())

    with pytest.raises(RuntimeError, match="session_id"):
        await adapter.create_session(cfg)


@pytest.mark.asyncio
async def test_copilot_client_adapter_uses_working_directory_when_sdk_workspace_missing() -> None:
    class MissingWorkspaceImpl(FakeCopilotImpl):
        async def create_session(self, config: dict[str, Any]) -> FakeCopilotSession:
            self.create_calls.append(config)
            self.created_session = FakeCopilotSession(workspace_path=None)
            return self.created_session

    adapter = _CopilotClientAdapterImpl(
        cast(Any, MissingWorkspaceImpl()),
        permission_handler="allow-all",
    )

    cfg = SessionConfiguration(permission_handler=DummyRequestHandler())
    cfg.set_working_directory(Path("/tmp/bench"))

    wrapped_session = await adapter.create_session(cfg)

    assert isinstance(wrapped_session, _CopilotSessionAdapterImpl)
    assert wrapped_session.workspace_path == Path("/tmp/bench")


def test_client_loader_initializes_clients_from_loader_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    """ClientLoader should register whichever clients its loader methods return."""
    sentinel_copilot = object()

    monkeypatch.setattr(ClientLoader, "load_copilot_client", lambda self, _rh: sentinel_copilot)

    loader = ClientLoader(logger=lambda _msg: None, requestHandler=DummyRequestHandler())

    assert loader.get_clients() == {
        "copilot": sentinel_copilot,
    }
