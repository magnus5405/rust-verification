import inspect
from typing import Any, Callable, Dict, List, Optional, Literal

from pathlib import Path
from copilot import CopilotSession, define_tool as define_copilot_tool
from copilot.generated.session_events import PermissionRequest as CopilotPermissionRequest
from copilot.generated.session_events import SessionEvent as CopilotSessionEvent
from copilot.session import (
    CustomAgentConfig as CopilotCustomAgentConfig,
    MCPRemoteServerConfig,
    SystemMessageReplaceConfig,
)
from copilot.session import MCPLocalServerConfig as CopilotMCPLocalServerConfig
from copilot.session import PermissionRequestResult as CopilotPermissionRequestResult
from copilot.session import SessionConfig as CopilotSessionConfig
from copilot.tools import Tool as CopilotTool

from src.models.model_interface import (
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
    MCPLocalServerConfig,
    ToolFactoryInterface,
    ToolRequestHandler,
    ToolRequest,
    ToolRequestResult,
    ToolRequestResultKind,
    SDKClient,
)
from src.models.sdk.copilot import CopilotClientImpl
from src.models.sdk.opencode import OpencodeClientImpl
from src.models.tools import ToolDef

"""Classes adapting the Copilot SDK to our internal model interface."""

# Copilot model config written by the config TUI.
COPILOT_CFG_PATH = (Path(__file__).resolve().parent / "config" / "config.yaml").resolve()


def _copilot_event_token_to_sdk_value() -> dict[str, str]:
    """Underscore Copilot tokens (``assistant_message_delta``) -> dotted enum values."""
    m: dict[str, str] = {}
    for event_type in SDKSessionEventType:
        if event_type is SDKSessionEventType.UNKNOWN:
            continue
        m[event_type.value.replace(".", "_")] = event_type.value
    return m


_COPILOT_EVENT_TOKEN_TO_SDK_VALUE = _copilot_event_token_to_sdk_value()


def _normalize_copilot_event_type_token(raw: Any) -> str:
    """Map Copilot event type tokens to :class:`SDKSessionEventType` string values."""
    token = getattr(raw, "value", raw)
    if not isinstance(token, str):
        raise ValueError("event type token must be str")
    mapped = _COPILOT_EVENT_TOKEN_TO_SDK_VALUE.get(token)
    if mapped is not None:
        return mapped
    try:
        SDKSessionEventType(token)
    except ValueError as exc:
        raise ValueError(f"unknown session event type: {token!r}") from exc
    return token


def _adapt_copilot_session_event(event: CopilotSessionEvent) -> SDKSessionEvent | None:
    """Convert a Copilot SessionEvent into an SDKSessionEvent.

    Returns None for unknown/unsupported event types.
    """
    raw_type = getattr(event, "type", None)
    try:
        normalized = _normalize_copilot_event_type_token(raw_type)
        event_type = SDKSessionEventType(normalized)
    except ValueError:
        return None

    return SDKSessionEvent(type=event_type, data=getattr(event, "data", None))


_COPILOT_NATIVE_TOOL_NAME_MAP: dict[str, str] = {
    "read": "view",
    "write": "write_file",
}


def _string_value(mapping: dict[str, Any], key: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


def _normalize_permission_tool_name(request_dict: dict[str, Any]) -> str:
    tool_name = _string_value(request_dict, "toolName")
    if tool_name:
        return _COPILOT_NATIVE_TOOL_NAME_MAP.get(tool_name, tool_name)
    kind = _string_value(request_dict, "kind")
    return _COPILOT_NATIVE_TOOL_NAME_MAP.get(kind, kind)


def _append_path(paths: list[str], value: Any) -> None:
    if isinstance(value, str) and value:
        paths.append(value)


def _normalized_permission_args(request_dict: dict[str, Any]) -> dict[str, Any]:
    args_raw = request_dict.get("args", {})
    args = dict(args_raw) if isinstance(args_raw, dict) else {}
    paths: list[str] = []

    for key in ("path", "fileName"):
        _append_path(paths, request_dict.get(key))

    possible_paths = request_dict.get("possiblePaths")
    if isinstance(possible_paths, list):
        for possible_path in possible_paths:
            _append_path(paths, possible_path)

    for key in ("path", "fileName"):
        _append_path(paths, args.get(key))

    if paths:
        args["path"] = paths[0]
        args["paths"] = paths
    return args


def CopilotRequestHandler(
    requestHandler: ToolRequestHandler, logger: Callable[[str], None]
) -> Callable[[CopilotPermissionRequest, dict[str, str]], CopilotPermissionRequestResult]:
    """Adapter to convert a generic ToolRequestHandler into a Copilot permission request handler."""

    def _handler(
        copilot_request: CopilotPermissionRequest,
        context: dict[str, str],
    ) -> CopilotPermissionRequestResult:
        copilot_request_dict: dict[str, Any] = copilot_request.to_dict()
        tool_name = _normalize_permission_tool_name(copilot_request_dict)
        tool_call_id = _string_value(copilot_request_dict, "toolCallId")
        args = _normalized_permission_args(copilot_request_dict)
        description = _string_value(copilot_request_dict, "toolDescription") or _string_value(
            copilot_request_dict, "intention"
        )
        tool_title = _string_value(copilot_request_dict, "toolTitle")

        # Log every key, value in the dict
        logger("Received permission request with context:")
        for key, v in context.items():
            logger(f"Context key: {key}, value: {v}")
        logger("Received permission request for tool:")
        for key in copilot_request_dict.keys():
            value = copilot_request_dict[key]
            if isinstance(value, dict):
                value_string = "{"
                for k, v in value.items():
                    value_string += f"{k}: {v}, "
                value_string += "}"
            else:
                value_string = repr(value)
            logger(f"Request key: {key}, value: {value_string}")

        tool_request = ToolRequest(
            name=tool_name,
            tool_call_id=tool_call_id,
            arguments=args,
            intention_summary=description,
            tool_title=tool_title,
        )

        logger("Calling the permission handler for tool request:")
        # Call the provided request handler and convert the result back to Copilot format
        result: ToolRequestResult = requestHandler.handle_request(tool_request)

        # log the type of the result object returned by the request handler
        logger(f"Result from request handler: {result}")
        # log all attributes of the ToolRequestResult object returned by the request handler
        logger(f"ToolRequestResult from handler: {result}")
        for attr in dir(result):
            if not attr.startswith("_") and not callable(getattr(result, attr)):
                logger(f"ToolRequestResult attribute: {attr} = {getattr(result, attr)}")

        copilot_kind: Literal["approved", "denied-by-rules"]

        match result.kind:
            case ToolRequestResultKind.ALLOWED_REQUEST:
                copilot_kind = "approved"
            case ToolRequestResultKind.REJECTED_REQUEST:
                copilot_kind = "denied-by-rules"
            case ToolRequestResultKind.NONEXISTENT_TOOL:
                copilot_kind = "denied-by-rules"
            case ToolRequestResultKind.NULL_REQUEST_RESULT:
                copilot_kind = "denied-by-rules"
            case _:
                copilot_kind = "denied-by-rules"

        copilot_result = CopilotPermissionRequestResult(
            kind=copilot_kind,
            rules=result.get_rules(),
            feedback=result.get_feedback(),
            message=result.get_message(),
            path=result.get_path(),
        )
        return copilot_result

    return _handler


def OpencodeRequestHandler(requestHandler: ToolRequestHandler) -> Callable[[Any], Any]:
    # TODO: implement adapter for tool use requests in OpenCode
    def _handler(request: Any) -> Any:
        del request
        return None

    return _handler


class ClientLoader:
    """Helper class to load and adapt clients from different SDKs into a common interface."""

    def __init__(self, logger: Callable[[str], None], requestHandler: Any = None):
        self.logger = logger
        self.requestHandler = requestHandler
        self.initializedClients = {}

        copilotSDKClient = self.load_copilot_client(logger)
        if copilotSDKClient is not None:
            self.initializedClients["copilot"] = copilotSDKClient

        try:
            opencodeSDKClient = self.load_opencode_client(logger)
        except NotImplementedError:
            opencodeSDKClient = None
        if opencodeSDKClient is not None:
            self.initializedClients["opencode"] = opencodeSDKClient
        try:
            claudeSDKClient = self.load_claude_client(logger)
        except NotImplementedError:
            claudeSDKClient = None
        if claudeSDKClient is not None:
            self.initializedClients["claude"] = claudeSDKClient

    def get_clients(self) -> dict[str, SDKClient]:
        return self.initializedClients

    def load_copilot_client(self, logger: Callable[[str], None]) -> SDKClient:
        copilotClientImpl = CopilotClientImpl()
        return self.CopilotClientAdapter(copilotClientImpl, logger)

    def load_opencode_client(self, logger: Callable[[str], None]) -> SDKClient:
        """Load the OpenCode client and adapt it to our SDKClient interface."""
        raise NotImplementedError("Opencode client is not implemented.")

    def OpencodeClientAdapter(self, client: OpencodeClientImpl) -> SDKClient:
        # TODO: OpenCode adapter to SDKClient class
        raise NotImplementedError("Opencode client is not implemented")

    def load_claude_client(self, logger: Callable[[str], None]) -> SDKClient:
        """Load the Anthropic Claude client and adapt it to our SDKClient interface."""
        return claude_client_adapter_Impl()

    def claude_client_adapter(self, client: Any) -> SDKClient:
        raise NotImplementedError("Claude client is not implemented.")

    def CopilotClientAdapter(self, client: CopilotClientImpl, logger) -> SDKClient:
        """Adapter to convert the CopilotClientImpl to our generic SDKClient interface."""
        return _CopilotClientAdapterImpl(client, logger)


def adapt_copilot_tools(tools: list[ToolDef]) -> list[CopilotTool]:
    """Tool factory for Copilot SDK benchmark tools."""

    def bind_tool(tool_def: ToolDef) -> CopilotTool:
        """Create a decorated Copilot tool function from a ToolDef instance."""
        return define_copilot_tool(
            name=tool_def.name,
            description=tool_def.description,
            params_type=tool_def.paramtypes,
            handler=tool_def.callable,
        )

    adapted_copilot_tools = [bind_tool(tool) for tool in tools]

    return adapted_copilot_tools


class CopilotMCPLocalServerConfigAdapter:
    """Adapter for translating SDK-agnostic MCP local-server config to Copilot config."""

    @staticmethod
    def adapt(config: MCPLocalServerConfig) -> CopilotMCPLocalServerConfig:
        adapted: CopilotMCPLocalServerConfig = {
            "tools": list(config.get("tools", [])),
            "command": config["command"],
            "args": list(config["args"]),
        }
        if "type" in config:
            adapted["type"] = config["type"]
        if "timeout" in config:
            adapted["timeout"] = config["timeout"]
        if "env" in config:
            adapted["env"] = dict(config["env"])
        if "cwd" in config:
            adapted["cwd"] = config["cwd"]
        return adapted

    @classmethod
    def adapt_mapping(
        cls,
        configs: dict[str, MCPLocalServerConfig] | None,
    ) -> dict[str, CopilotMCPLocalServerConfig | MCPRemoteServerConfig]:
        if not configs:
            return {}
        return {
            server_name: cls.adapt(server_config) for server_name, server_config in configs.items()
        }


class _CopilotClientAdapterImpl(SDKClient):
    """Adapter wrapping CopilotClientImpl to expose SDKClient interface."""

    def __init__(
        self,
        copilot_impl: CopilotClientImpl,
        logger: Any = None,
        *,
        permission_handler: Any = None,
    ) -> None:
        """Initialize adapter with a CopilotClientImpl instance.

        Args:
            copilot_impl: The underlying Copilot client implementation
        """
        self._impl = copilot_impl
        self._session: SDKSession | None = None
        self.logger = logger
        self._default_permission_handler = permission_handler
        super().__init__(model_name=copilot_impl.model_name, config=copilot_impl.config)

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """Delegate token usage to the underlying implementation."""
        return self._impl.get_token_usage()

    async def start(self) -> None:
        """Start the underlying SDK backend."""
        await self._impl.start()

    async def stop(self) -> None:
        """Stop the underlying SDK backend."""
        await self._impl.stop()

    async def list_models(self) -> list[Any]:
        """Delegate model discovery to the underlying implementation."""
        return await self._impl.list_models()

    async def get_authenticated_user(self) -> str | None:
        """Return the authenticated user when available."""
        return await self._impl.get_authenticated_user()

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession:
        """Create a new Copilot session with the given configuration.

        Args:
            session_cfg: Configuration for the new session
        """

        copilot_tools = adapt_copilot_tools(getattr(session_cfg, "tools", []) or [])

        permission_handler: ToolRequestHandler = (
            getattr(session_cfg, "permission_handler", None) or self._default_permission_handler
        )
        if permission_handler is None:
            raise RuntimeError("Attempt to create a session without a permission handler")

        copilot_permission_handler = CopilotRequestHandler(permission_handler, self.logger)

        # Convert SubagentConfiguration to the format used by Copilot SDK
        copilot_subagent_configurations: List[CopilotCustomAgentConfig] = []
        for subagent_cfg in getattr(session_cfg, "subagent_configurations", None) or []:
            copilot_subagent_configurations.append(
                CopilotCustomAgentConfig(
                    {
                        "name": subagent_cfg.client,
                        "display_name": subagent_cfg.client,
                        "description": "",
                        "tools": subagent_cfg.tools,
                        "prompt": subagent_cfg.user_prompt,
                    }
                )
            )

        get_config_directory = getattr(session_cfg, "get_config_directory", None)
        if callable(get_config_directory):
            config_directory = get_config_directory()
        else:
            config_directory = getattr(session_cfg, "config_directory", None)

        get_working_directory = getattr(session_cfg, "get_working_directory", None)
        if callable(get_working_directory):
            working_directory = get_working_directory()
        else:
            working_directory = getattr(session_cfg, "working_directory", None)

        copilot_mcp_servers: dict[str, CopilotMCPLocalServerConfig | MCPRemoteServerConfig] = {}
        copilot_mcp_servers = CopilotMCPLocalServerConfigAdapter.adapt_mapping(
            getattr(session_cfg, "mcp_servers", None) or {}
        )

        copilot_config_dict: CopilotSessionConfig = {
            "tools": copilot_tools,
            "model": getattr(session_cfg, "model", None) or "",
            "streaming": bool(getattr(session_cfg, "streaming", False)),
            "skill_directories": getattr(session_cfg, "skill_directories", None) or [],
            "on_permission_request": copilot_permission_handler,
            # Keep these raw fields for adapter-level tests and lightweight fakes.
            "config_dir": config_directory,
        }
        if copilot_subagent_configurations:
            copilot_config_dict["custom_agents"] = copilot_subagent_configurations
        if config_directory is not None:
            copilot_config_dict["config_dir"] = str(config_directory)
        if working_directory is not None:
            copilot_config_dict["working_directory"] = str(working_directory)
        available_tools = getattr(session_cfg, "available_tools", None)
        if available_tools is not None:
            copilot_config_dict["available_tools"] = list(available_tools)
        excluded_tools = getattr(session_cfg, "excluded_tools", None)
        if excluded_tools is not None:
            copilot_config_dict["excluded_tools"] = list(excluded_tools)
        if copilot_mcp_servers:
            copilot_config_dict["mcp_servers"] = copilot_mcp_servers
        if isinstance(permission_handler, ToolRequestHandler):
            copilot_config_dict["on_permission_request"] = copilot_permission_handler

        reasoning_effort_raw = getattr(session_cfg, "reasoning_effort", None)
        if reasoning_effort_raw:
            reasoning_effort: Literal["low", "medium", "high", "xhigh"]
            match reasoning_effort_raw:
                case "low":
                    reasoning_effort = "low"
                case "medium":
                    reasoning_effort = "medium"
                case "high":
                    reasoning_effort = "high"
                case "xhigh":
                    reasoning_effort = "xhigh"
                case _:
                    raise ValueError(
                        f"Invalid reasoning_effort value for Copilot SDK: {reasoning_effort_raw}"
                    )
            copilot_config_dict["reasoning_effort"] = reasoning_effort

        system_prompt = getattr(session_cfg, "system_prompt", None) or ""
        if system_prompt != "":
            system_message: SystemMessageReplaceConfig = {"mode": "replace", "content": system_prompt}
            copilot_config_dict["system_message"] = system_message

        copilot_session = await self._impl.create_session(copilot_config_dict)
        self._session = _CopilotSessionAdapterImpl(copilot_session)
        return self._session

    async def stop_session(self) -> None:
        """Stop and clear the active Copilot session, if one exists."""
        if self._session is not None:
            await self._session.abort()
        self._session = None

    def get_session(self) -> SDKSession | None:
        """Return the active Copilot session adapter, if one exists."""
        return self._session

    def get_tool_factory(self) -> ToolFactoryInterface[Any, Any] | None:
        """Copilot sessions do not expose a separate tool factory on the client."""
        return None


class _CopilotSessionAdapterImpl(SDKSession):
    """Adapter wrapping a Copilot session to expose SDKSession interface."""
    _session: CopilotSession

    def __init__(self, copilot_session: CopilotSession) -> None:
        """Initialize adapter with a Copilot session instance."""
        self._session = copilot_session

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        """Register a callback for streaming events from the Copilot session."""

        def _on_copilot_event(event: CopilotSessionEvent) -> None:
            adapted = _adapt_copilot_session_event(event)
            if adapted is not None:
                handler(adapted)

        unsubscribe = self._session.on(_on_copilot_event)
        return unsubscribe if callable(unsubscribe) else (lambda: None)

    async def send(self, payload: SDKSessionPayload) -> None:
        """Send a payload to the Copilot session without waiting for idle."""
        prompt = payload.get("prompt", "")
        await self._session.send(prompt=prompt)

    async def send_message(self, message: str) -> None:
        """Send a message to the Copilot session."""
        await self.send({"prompt": message, "timeout": 0.0})

    async def abort(self) -> None:
        """Abort the active Copilot session turn when supported by the SDK."""
        for method_name in ("abort", "stop", "close"):
            method = getattr(self._session, method_name, None)
            if method is None:
                continue
            result = method()
            if inspect.isawaitable(result):
                await result
            return

    async def send_and_wait(self, payload: SDKSessionPayload) -> None:
        """Send payload to the Copilot session and wait for completion."""
        prompt = payload.get("prompt", "")
        timeout = payload.get("timeout", None)
        assert timeout is not None, "send_and_wait requires a timeout value in the payload"
        await self._session.send_and_wait(prompt=prompt, timeout=timeout)

    async def receive_message(self) -> str:
        """Receive a message from the Copilot session.

        Note: The Copilot session interface may not support direct receive,
        so this is a placeholder for compatibility with SDKSession.
        """
        return ""


class claude_client_adapter_Impl(SDKClient):
    """Minimal adapter registering the Anthropic Claude SDK as a known client.

    Uses AnthropicConfigModelProvider for auth and model discovery.
    Benchmark session execution is not yet implemented.
    """

    def __init__(self) -> None:
        super().__init__(model_name="claude", config={})
        self._provider = None
        self._session: SDKSession | None = None

    def _get_provider(self):
        if self._provider is None:
            from src.tui.config.services.auth import AnthropicConfigModelProvider
            self._provider = AnthropicConfigModelProvider(sdk_id="claude")
        return self._provider

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        return None

    async def start(self) -> None:
        await self._get_provider().start()

    async def stop(self) -> None:
        if self._provider is not None:
            await self._provider.stop()

    async def list_models(self) -> list:
        return await self._get_provider().list_models()

    async def get_authenticated_user(self) -> str | None:
        return await self._get_provider().get_authenticated_user()

    async def create_session(self, session_cfg) -> SDKSession:
        raise NotImplementedError("Claude SDK benchmark session execution is not yet implemented.")

    async def stop_session(self) -> None:
        self._session = None

    def get_session(self) -> SDKSession | None:
        return self._session
