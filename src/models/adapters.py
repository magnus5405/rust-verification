import inspect
from typing import Any, Callable, Dict, List, Optional, Literal, cast

from pathlib import Path
from copilot import CopilotSession, define_tool as define_copilot_tool
from copilot.session import SessionConfig as CopilotSessionConfig
from copilot.generated.session_events import PermissionRequest as CopilotPermissionRequest
from copilot.generated.session_events import SessionEvent as CopilotSessionEvent
from copilot.session import ProviderConfig as CopilotProviderConfig

from copilot.session import (
    CustomAgentConfig as CopilotCustomAgentConfig,
    MCPHTTPServerConfig as CopilotMCPHTTPServerConfig,
    MCPStdioServerConfig as CopilotMCPStdioServerConfig,
    PermissionRequestResult as CopilotPermissionRequestResult,
    SystemMessageReplaceConfig,
)
from copilot.tools import Tool as CopilotTool

from src.models.config.config import SDKProviderKind
from src.models.model_interface import (
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
    MCPLocalServerConfig,
    ToolFactoryInterface,
    ToolRequestArgs,
    ToolRequestHandler,
    ToolRequest,
    ToolRequestResult,
    ToolRequestResultKind,
    SDKClient,
)
from src.models.sdk.copilot import CopilotClientImpl
from src.models.tools import ToolDef

"""Classes adapting the Copilot SDK to our internal model interface."""

# Copilot model config written by the config TUI.
COPILOT_CFG_PATH = (Path(__file__).resolve().parent / "config" / "config.yaml").resolve()

from src.models.sdk.copilot import EXCLUDED_COPILOT_TOOLS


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


def _coerce_path(value: Any) -> Path | None:
    if value is None:
        return None
    if isinstance(value, Path):
        return value
    if isinstance(value, str):
        return Path(value) if value else None
    try:
        return Path(value)
    except TypeError:
        return None


_COPILOT_NATIVE_TOOL_NAME_MAP: dict[str, str] = {
    "read": "view",
    "write": "write_file",
}


def _string_value(mapping: dict[str, Any], key: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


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
        tool_name = _string_value(copilot_request_dict, "toolName")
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

        paths = args.get("paths", [])
        path = args.get("path", None)
        if path is not None:
            paths.append(path)

        arguments: ToolRequestArgs = ToolRequestArgs(
            paths=paths,
            skills=args.get("skills", []),
        )

        tool_request = ToolRequest(
            name=tool_name,
            tool_call_id=tool_call_id,
            arguments=arguments,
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

        copilot_kind: Literal[
            "approve-once",
            "reject",
            "user-not-available",
            "no-result",]

        match result.kind:
            case ToolRequestResultKind.ALLOWED_REQUEST:
                copilot_kind = "approve-once"
            case ToolRequestResultKind.REJECTED_REQUEST:
                copilot_kind = "reject"
            case ToolRequestResultKind.NONEXISTENT_TOOL:
                copilot_kind = "reject"
            case ToolRequestResultKind.NULL_REQUEST_RESULT:
                copilot_kind = "reject"
        copilot_result = CopilotPermissionRequestResult(
            kind=copilot_kind,
        )
        return copilot_result

    return _handler


class ClientLoader:
    """Helper class to load and adapt clients from different SDKs into a common interface."""

    def __init__(self, logger: Callable[[str], None], requestHandler: Any = None) -> None:
        self.logger = logger
        self.requestHandler = requestHandler
        self.initializedClients: dict[str, SDKClient] = {}

        copilotSDKClient = self.load_copilot_client(logger)
        if copilotSDKClient is not None:
            self.initializedClients["copilot"] = copilotSDKClient

    def get_clients(self) -> dict[str, SDKClient]:
        return self.initializedClients

    def load_copilot_client(self, logger: Callable[[str], None]) -> SDKClient:
        copilotClientImpl = CopilotClientImpl()
        return self.CopilotClientAdapter(copilotClientImpl, logger)

    def CopilotClientAdapter(
        self,
        client: CopilotClientImpl,
        logger: Callable[[str], None],
    ) -> SDKClient:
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


def _provider_kind_from_session_config(session_cfg: SessionConfiguration) -> str:
    provider_config = getattr(session_cfg, "provider_config", None)
    provider_kind = getattr(provider_config, "provider_kind", None)
    if provider_kind is not None:
        return str(getattr(provider_kind, "value", provider_kind))
    provider_type = getattr(provider_config, "type", None)
    if provider_type is not None and not isinstance(provider_config, dict):
        return str(getattr(provider_type, "value", provider_type))
    provider_id = getattr(session_cfg, "provider_id", "")
    return str(provider_id or "")


class CopilotMCPLocalServerConfigAdapter:
    """Adapter for translating SDK-agnostic MCP local-server config to Copilot config."""

    @staticmethod
    def adapt(config: MCPLocalServerConfig) -> CopilotMCPStdioServerConfig:
        adapted: CopilotMCPStdioServerConfig = {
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
    ) -> dict[str, CopilotMCPStdioServerConfig | CopilotMCPHTTPServerConfig]:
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
        logger: Callable[[str], None] = lambda _msg: None,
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
        super().__init__()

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

        allowed_tool_names: list[str] = []
        for copilot_tool in copilot_tools:
            allowed_tool_names.append(copilot_tool.name)

        # Allow the builtin `skill` tool if any skills are configured.
        if len(getattr(session_cfg, "skills", []) or []) > 0:
            allowed_tool_names.append("skill")

        for tool in (getattr(session_cfg, "available_tools", None) or []):
            allowed_tool_names.append(tool)

        #Remove duplicate names
        allowed_tool_names = list(set(allowed_tool_names))

        permission_handler: ToolRequestHandler = (
            getattr(session_cfg, "permission_handler", None) or self._default_permission_handler
        )

        copilot_permission_handler = CopilotRequestHandler(permission_handler, self.logger)

        # Convert SubagentConfiguration to the format used by Copilot SDK
        copilot_subagent_configurations: List[CopilotCustomAgentConfig] = []
        for subagent_cfg in getattr(session_cfg, "subagent_configurations", None) or []:
            agent_config: dict[str, Any] = {
                "name": subagent_cfg.client,
                "display_name": subagent_cfg.client,
                "description": getattr(subagent_cfg, "description", "") or "",
                "tools": subagent_cfg.tools,
                "prompt": subagent_cfg.user_prompt,
            }
            skills = getattr(subagent_cfg, "skills", None)
            if skills:
                agent_config["skills"] = list(skills)
            copilot_subagent_configurations.append(cast(CopilotCustomAgentConfig, agent_config))

        get_working_directory = getattr(session_cfg, "get_working_directory", None)
        if callable(get_working_directory):
            working_directory = get_working_directory()
        else:
            working_directory = getattr(session_cfg, "working_directory", None)

        copilot_mcp_servers: dict[str, CopilotMCPStdioServerConfig | CopilotMCPHTTPServerConfig] = (
            {}
        )
        copilot_mcp_servers = CopilotMCPLocalServerConfigAdapter.adapt_mapping(
            getattr(session_cfg, "mcp_servers", None) or {}
        )


        copilot_config_dict: CopilotSessionConfig = {
            "tools": copilot_tools,
            "available_tools": allowed_tool_names,
            "excluded_tools": EXCLUDED_COPILOT_TOOLS,
            "streaming": bool(getattr(session_cfg, "streaming", False)),
            "include_sub_agent_streaming_events": bool(
                getattr(session_cfg, "include_sub_agent_streaming_events", True)
            ),
            "skill_directories": getattr(session_cfg, "skill_directories", None) or [],
            "on_permission_request": copilot_permission_handler,
        }
        model = getattr(session_cfg, "model", None)
        if model:
            copilot_config_dict["model"] = model

        provider_config = self._build_copilot_provider_config(session_cfg)
        if provider_config:
            copilot_config_dict["provider"] = provider_config
        provider_kind = _provider_kind_from_session_config(session_cfg)
        if provider_kind:
            cast(dict[str, Any], copilot_config_dict)["_provider_kind"] = provider_kind

        model_capabilities = getattr(session_cfg, "model_capabilities", None)
        if model_capabilities is not None:
            cast(dict[str, Any], copilot_config_dict)["model_capabilities"] = model_capabilities

        if copilot_subagent_configurations:
            copilot_config_dict["custom_agents"] = copilot_subagent_configurations
        default_agent_excluded_tools = getattr(session_cfg, "default_agent_excluded_tools", None)
        if default_agent_excluded_tools:
            copilot_config_dict["default_agent"] = {
                "excluded_tools": list(default_agent_excluded_tools)
            }

        if working_directory is not None:
            copilot_config_dict["working_directory"] = str(working_directory)

        if copilot_mcp_servers:
            copilot_config_dict["mcp_servers"] = copilot_mcp_servers
        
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
            system_message: SystemMessageReplaceConfig = {
                "mode": "replace",
                "content": system_prompt,
            }
            copilot_config_dict["system_message"] = system_message

        copilot_session = await self._impl.create_session(copilot_config_dict)
        self._session = _CopilotSessionAdapterImpl(
            copilot_session,
            workspace_path=working_directory,
            require_workspace_path=working_directory is not None,
        )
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

    def _build_copilot_provider_config(
        self, session_cfg: SessionConfiguration
    ) -> Optional[CopilotProviderConfig]:
        provider_config = session_cfg.provider_config
        if provider_config is None:
            return None

        if isinstance(provider_config, dict):
            return cast(CopilotProviderConfig, provider_config)

        provider_kind = provider_config.provider_kind
        if provider_kind in {SDKProviderKind.COPILOT, SDKProviderKind.GITHUB_COPILOT}:
            return None

        copilot_provider_kind = self._normalize_provider_kind(provider_kind)

        api_key = provider_config.api_key
        if not isinstance(api_key, str) or not api_key:
            api_key = ""

        wire_api = provider_config.wire_api
        if wire_api is None:
            return None

        base_url = provider_config.base_url
        if not isinstance(base_url, str) or not base_url:
            return None

        copilot_provider_config: CopilotProviderConfig = CopilotProviderConfig(
            type=copilot_provider_kind,
            api_key=api_key,
            wire_api=wire_api.value,
            base_url=base_url,
        )
        return copilot_provider_config

    def _normalize_provider_kind(
        self, provider_kind: SDKProviderKind
    ) -> Literal["openai", "azure", "anthropic"]:
        match provider_kind:
            case (
                SDKProviderKind.OPENAI_COMPATIBLE | SDKProviderKind.OPENAI | SDKProviderKind.OLLAMA
            ):
                return "openai"
            case SDKProviderKind.ANTHROPIC:
                return "anthropic"
            case SDKProviderKind.COPILOT | SDKProviderKind.GITHUB_COPILOT:
                return "openai"


class _CopilotSessionAdapterImpl(SDKSession):
    """Adapter wrapping a Copilot session to expose SDKSession interface."""

    _session: CopilotSession

    def __init__(
        self,
        copilot_session: CopilotSession,
        *,
        workspace_path: Path | str | None = None,
        require_workspace_path: bool = False,
    ) -> None:
        """Initialize adapter with a Copilot session instance."""
        self._session = copilot_session
        session_id = getattr(copilot_session, "session_id", None)
        if not isinstance(session_id, str) or not session_id:
            raise RuntimeError(
                "Invalid Copilot session: missing non-empty session_id "
                f"on {type(copilot_session).__name__}."
            )
        self._session_id = session_id

        sdk_workspace_path = _coerce_path(getattr(copilot_session, "workspace_path", None))
        self._workspace_path = sdk_workspace_path or _coerce_path(workspace_path)
        if require_workspace_path and self._workspace_path is None:
            raise RuntimeError(
                "Invalid Copilot session: missing workspace_path and no working_directory "
                "fallback was available."
            )

    @property
    def session_id(self) -> str:
        """Return the SDK session ID for logging and follow-up operations."""
        return self._session_id

    @property
    def workspace_path(self) -> Path | None:
        """Return the SDK workspace path, or the configured working directory fallback."""
        return self._workspace_path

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
