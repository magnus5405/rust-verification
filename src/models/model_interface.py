"""Model and SDK tool interfaces for AI code generation and configuration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Generic, List, Literal, Optional, TypeVar, TypedDict

from typing_extensions import NotRequired

from src.models.tools import ToolDef

if TYPE_CHECKING:
    from src.models.config.config import ProviderConfig

ToolT = TypeVar("ToolT")
ToolStateT = TypeVar("ToolStateT")

class SDKSessionPayload(TypedDict):
    """Typed dictionary containing the prompt and timeout, to be used whenever calling .send methods on SDK sessions."""
    timeout: float # Timeout in seconds
    prompt: str # The prompt to send to the model session

class ToolFactoryInterface(ABC, Generic[ToolT, ToolStateT]):
    """SDK-agnostic contract for workspace-bound tool factories."""

    @abstractmethod
    def create_tools(
        self,
        workspace: Path,
        on_output: Callable[[str], None] | None = None,
    ) -> tuple[list[ToolT], ToolStateT]:
        """Create tools and associated state bound to *workspace*."""
        raise NotImplementedError


class SDKClient(ABC):
    """Abstract interface for AI models."""

    @abstractmethod
    def __init__(self, model_name: Optional[str] = None, config: Optional[Dict[str, Any]] = None):
        """
        Initialize the model.

        Args:
            model_name: Name/identifier of the model
            config: Optional configuration dictionary
        """
        self.model_name = model_name
        self.config = config or {}

    @abstractmethod
    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """
        Get token usage statistics if available.

        Returns:
            Dictionary with token usage info or None
        """
        return None

    async def start(self) -> None:
        """Start backend resources needed before model discovery or chat."""
        return None

    async def stop(self) -> None:
        """Stop backend resources when the client is no longer needed."""
        await self.stop_session()

    async def list_models(self) -> list["ModelSelectionOption"]:
        """Return available models for the backend when supported."""
        raise NotImplementedError("Model discovery is not implemented for this SDK client.")

    async def get_authenticated_user(self) -> str | None:
        """Return the authenticated user when the backend exposes it."""
        return None

    @abstractmethod
    async def create_session(self, session_cfg: "SessionConfiguration") -> "SDKSession | None":
        """Create and return a backend session using the provided configuration."""
        raise NotImplementedError

    @abstractmethod
    async def stop_session(self) -> None:
        """Stop and clear any currently active backend session."""
        raise NotImplementedError

    @abstractmethod
    def get_session(self) -> "SDKSession | None":
        """Return the currently active backend session, if any."""
        raise NotImplementedError


class SDKSession(ABC):
    """Abstract interface for an interactive model session"""

    @abstractmethod
    async def send(self, payload: SDKSessionPayload) -> None:
        """Send a payload without waiting for the turn to finish."""
        raise NotImplementedError

    @abstractmethod
    def on(self, handler: Callable[["SDKSessionEvent"], None]) -> Callable[[], None]:
        """Register a stream-event callback and return an unsubscribe function."""
        raise NotImplementedError

    @abstractmethod
    async def send_message(self, message: str) -> None:
        """Send a message to the model session."""
        raise NotImplementedError

    @abstractmethod
    async def receive_message(self) -> str:
        """Receive a message from the model session."""
        raise NotImplementedError

    @abstractmethod
    async def abort(self) -> None:
        """Abort any active work running in this session."""
        raise NotImplementedError

    @abstractmethod
    async def send_and_wait(
        self,
        payload: SDKSessionPayload
    ) -> None:
        """Send payload to the model session and wait until processing is complete."""
        raise NotImplementedError


class SDKSessionEventType(str, Enum):
    """SDK-neutral stream event types consumed by benchmark/config TUIs."""

    ABORT = "abort"
    ASSISTANT_INTENT = "assistant.intent"
    ASSISTANT_MESSAGE = "assistant.message"
    ASSISTANT_MESSAGE_DELTA = "assistant.message_delta"
    ASSISTANT_REASONING = "assistant.reasoning"
    ASSISTANT_REASONING_DELTA = "assistant.reasoning_delta"
    ASSISTANT_STREAMING_DELTA = "assistant.streaming_delta"
    ASSISTANT_TURN_END = "assistant.turn_end"
    ASSISTANT_TURN_START = "assistant.turn_start"
    ASSISTANT_USAGE = "assistant.usage"
    COMMAND_COMPLETED = "command.completed"
    COMMAND_QUEUED = "command.queued"
    ELICITATION_COMPLETED = "elicitation.completed"
    ELICITATION_REQUESTED = "elicitation.requested"
    EXIT_PLAN_MODE_COMPLETED = "exit_plan_mode.completed"
    EXIT_PLAN_MODE_REQUESTED = "exit_plan_mode.requested"
    EXTERNAL_TOOL_COMPLETED = "external_tool.completed"
    EXTERNAL_TOOL_REQUESTED = "external_tool.requested"
    HOOK_END = "hook.end"
    HOOK_START = "hook.start"
    PENDING_MESSAGES_MODIFIED = "pending_messages.modified"
    PERMISSION_COMPLETED = "permission.completed"
    PERMISSION_REQUESTED = "permission.requested"
    SESSION_COMPACTION_COMPLETE = "session.compaction_complete"
    SESSION_COMPACTION_START = "session.compaction_start"
    SESSION_CONTEXT_CHANGED = "session.context_changed"
    SESSION_ERROR = "session.error"
    SESSION_HANDOFF = "session.handoff"
    SESSION_IDLE = "session.idle"
    SESSION_INFO = "session.info"
    SESSION_MODEL_CHANGE = "session.model_change"
    SESSION_MODE_CHANGED = "session.mode_changed"
    SESSION_PLAN_CHANGED = "session.plan_changed"
    SESSION_RESUME = "session.resume"
    SESSION_SHUTDOWN = "session.shutdown"
    SESSION_SNAPSHOT_REWIND = "session.snapshot_rewind"
    SESSION_START = "session.start"
    SESSION_TASK_COMPLETE = "session.task_complete"
    SESSION_TITLE_CHANGED = "session.title_changed"
    SESSION_TRUNCATION = "session.truncation"
    SESSION_USAGE_INFO = "session.usage_info"
    SESSION_WARNING = "session.warning"
    SESSION_WORKSPACE_FILE_CHANGED = "session.workspace_file_changed"
    SKILL_INVOKED = "skill.invoked"
    SUBAGENT_COMPLETED = "subagent.completed"
    SUBAGENT_DESELECTED = "subagent.deselected"
    SUBAGENT_FAILED = "subagent.failed"
    SUBAGENT_SELECTED = "subagent.selected"
    SUBAGENT_STARTED = "subagent.started"
    SYSTEM_MESSAGE = "system.message"
    TOOL_EXECUTION_COMPLETE = "tool.execution_complete"
    TOOL_EXECUTION_PARTIAL_RESULT = "tool.execution_partial_result"
    TOOL_EXECUTION_PROGRESS = "tool.execution_progress"
    TOOL_EXECUTION_START = "tool.execution_start"
    TOOL_USER_REQUESTED = "tool.user_requested"
    USER_INPUT_COMPLETED = "user_input.completed"
    USER_INPUT_REQUESTED = "user_input.requested"
    USER_MESSAGE = "user.message"
    # UNKNOWN is used for forward compatibility
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class SDKSessionEventData:
    agents: list[str]
    shells: list[str]

@dataclass(frozen=True)
class SDKSessionEvent:
    """Normalized event object with the same shape used by TUI stream callbacks."""

    type: SDKSessionEventType
    data: Any | None = None



@dataclass(frozen=True)
class ToolRequestArgs:
    """Typed dictionary for tool request arguments, with string keys and values."""
    paths: list[str]
    skills: list[str]


class ToolRequest:
    name: str

    tool_call_id: str

    arguments: ToolRequestArgs

    intention_summary: str | None = None

    tool_title: str | None = None

    def __init__(
        self,
        name: str,
        tool_call_id: str,
        arguments: ToolRequestArgs,
        intention_summary: str | None = None,
        tool_title: str | None = None,
    ):
        self.name = name
        self.tool_call_id = tool_call_id
        self.arguments = arguments
        self.intention_summary = intention_summary
        self.tool_title = tool_title

    def get_tool_name(self) -> str:
        return self.name

    def get_tool_call_id(self) -> Optional[str]:
        """Unique identifier for the tool call"""
        return self.tool_call_id

    def get_arguments(self) -> ToolRequestArgs:
        """Arguments to pass to the tool, format depends on the tool used"""
        return self.arguments

    def get_intention_summary(self) -> Optional[str]:
        """Return the intention behind the tool request, if any."""
        return self.intention_summary

    def get_tool_title(self) -> Optional[str]:
        """Human-readable display title for the tool"""
        return self.tool_title


class ToolRequestResultKind(str, Enum):
    NULL_REQUEST_RESULT = "none"
    ALLOWED_REQUEST = "allowed"
    REJECTED_REQUEST = "rejected"
    NONEXISTENT_TOOL = "nonexistent"


class SDKClientKind(str, Enum):
    COPILOT_CLIENT = "copilot"


def normalize_sdk_client_id(client: Any) -> str:
    """Normalize enum or legacy string client identifiers to backend ids."""
    raw = getattr(client, "value", client)
    if not isinstance(raw, str):
        return str(raw) if raw is not None else ""

    try:
        return SDKClientKind(raw).value
    except ValueError:
        pass

    prefix = f"{SDKClientKind.__name__}."
    if raw.startswith(prefix):
        member_name = raw[len(prefix) :]
        try:
            return SDKClientKind[member_name].value
        except KeyError:
            return raw

    return raw


class ToolRequestResult:
    kind: ToolRequestResultKind = ToolRequestResultKind.NULL_REQUEST_RESULT
    rules: List[str] = []
    feedback: str = ""
    message: str = ""
    path: str = ""

    def get_kind(self) -> str:
        """Return a list of categories describing the nature of the result."""
        return self.kind

    def get_rules(self) -> list[str]:
        """Return a list of rules derived from the tool request result."""
        return self.rules

    def get_feedback(self) -> str:
        """Return optional feedback text for the model based on the tool result."""
        return self.feedback

    def get_message(self) -> str:
        """Return an optional message to log or display based on the tool result."""
        return self.message

    def get_path(self) -> str:
        """Return an optional file path associated with the tool result."""
        return self.path


class ToolRequestHandler(ABC):
    """Abstract interface for handling model requests and responses."""

    @abstractmethod
    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        """
        Handle a model request.

        Args:
            request: The tool request to handle

        Returns:
            The result of the tool request
        """
        pass


class SubagentConfiguration:
    client: str
    streaming: bool
    tools: list[str]
    user_prompt: str
    skills: list[str]
    description: str

    def __init__(
        self,
        client: str,
        streaming: bool,
        tools: list[str],
        user_prompt: str,
        skills: list[str] | None = None,
        description: str = "",
    ):
        self.client = client
        self.streaming = streaming
        self.tools = tools
        self.user_prompt = user_prompt
        self.skills = list(skills or [])
        self.description = description


class MCPLocalServerConfig(TypedDict, total=False):
    """SDK-agnostic configuration for local/stdio MCP servers."""

    tools: list[str]
    type: NotRequired[Literal["local", "stdio"]]
    timeout: NotRequired[int]
    command: str
    args: list[str]
    env: NotRequired[dict[str, str]]
    cwd: NotRequired[str]


class SessionConfiguration:
    def __init__(
        self,
        permission_handler: ToolRequestHandler,
        client: str = "",
        model: str = "",
        streaming: bool = False,
        system_prompt: str = "",
        user_prompt: str = "",
        tools: list[ToolDef] = [],
        reasoning_effort: str = "",
        skill_directories: list[str] = [],
        subagent_configurations: list[SubagentConfiguration] = [],
        mcp_servers: dict[str, MCPLocalServerConfig] | None = None,
        working_directory: Path | None = None,
        available_tools: list[str] | None = None,
        excluded_tools: list[str] | None = None,
        default_agent_excluded_tools: list[str] | None = None,
        include_sub_agent_streaming_events: bool = True,
        provider_id: str = "",
        provider_config: Optional[ProviderConfig] = None,
        model_capabilities: Any | None = None,
    ) -> None:
        self.permission_handler = permission_handler
        self.client = normalize_sdk_client_id(client)
        self.model = model
        self.streaming = streaming
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        self.tools = tools
        self.reasoning_effort = reasoning_effort
        self.skill_directories = skill_directories
        self.subagent_configurations = subagent_configurations
        self.mcp_servers = mcp_servers or {}
        self.working_directory = working_directory
        self.available_tools = available_tools
        self.excluded_tools = excluded_tools
        self.default_agent_excluded_tools = default_agent_excluded_tools
        self.include_sub_agent_streaming_events = include_sub_agent_streaming_events
        self.provider_id = provider_id
        self.provider_config = provider_config
        self.model_capabilities = model_capabilities

    def get_client_id(self) -> str:
        """Return the identifier of the client/backend to use for the session."""
        return self.client

    def get_model_id(self) -> str:
        """Return the identifier of the model to use."""
        return self.model

    def get_provider_id(self) -> str:
        """Return the selected provider profile identifier."""
        return self.provider_id

    def get_provider_config(self) -> ProviderConfig | None:
        """Return Copilot SDK custom provider configuration, if any."""
        return self.provider_config

    def get_streaming_enabled(self) -> bool:
        """Return whether streaming mode is enabled for the model."""
        return self.streaming

    def get_system_prompt(self) -> str:
        """Return an optional system prompt to guide the model's behavior."""
        return self.system_prompt

    def get_tools(self) -> list[ToolDef]:
        """Return an optional list of tools to provide to the model."""
        return self.tools

    def get_permission_handler(self) -> ToolRequestHandler | None:
        """Return an optional permission handler for model tool requests."""
        return self.permission_handler

    def get_reasoning_effort(self) -> str:
        return self.reasoning_effort

    def get_mcp_servers(self) -> dict[str, MCPLocalServerConfig]:
        """Return configured MCP local server definitions keyed by server name."""
        return self.mcp_servers

    def get_config_directory(self) -> Optional[Path]:
        """Return an optional directory path for session-specific config or state."""
        return self.config_directory if hasattr(self, "config_directory") else None

    def set_config_directory(self, path: Path) -> None:
        """Set a directory path for session-specific config or state."""
        self.config_directory = path

    def get_working_directory(self) -> Optional[Path]:
        """Return the benchmark workspace directory for SDK-native tools."""
        return self.working_directory

    def set_working_directory(self, path: Path) -> None:
        """Set the benchmark workspace directory for SDK-native tools."""
        self.working_directory = path


# Configuration model interfaces for TUI-driven model selection and testing


@dataclass(frozen=True)
class ModelSelectionOption:
    """Configurable model option shown in the configuration UI."""

    id: str
    name: str
    supported_reasoning_efforts: list[str]
    default_reasoning_effort: str | None = None


@dataclass(frozen=True)
class SdkSelectionOption:
    """Configurable SDK option shown in the configuration UI."""

    id: str
    name: str


class ConfigSessionEventKind(str, Enum):
    """SDK-neutral session event categories consumed by the config TUI."""

    MESSAGE_DELTA = "message_delta"
    USAGE = "usage"
    IDLE = "idle"


@dataclass(frozen=True)
class ConfigChatSessionEvent:
    """Streaming event emitted by a config chat session."""

    kind: ConfigSessionEventKind
    delta_content: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class ConfigChatSessionInterface(ABC):
    """Session abstraction used by the config TUI for quick connectivity checks."""

    @abstractmethod
    def on_event(self, handler: Callable[[ConfigChatSessionEvent], None]) -> None:
        """Register an event callback."""
        raise NotImplementedError

    @abstractmethod
    async def send_and_wait(self, prompt: str) -> None:
        """Send a prompt and wait until the model is idle."""
        raise NotImplementedError


class ConfigModelInterface(ABC):
    """Provider abstraction for config model discovery and validation chat."""

    @abstractmethod
    async def start(self) -> None:
        """Start backend resources and authenticate if needed."""
        raise NotImplementedError

    @abstractmethod
    async def stop(self) -> None:
        """Stop backend resources."""
        raise NotImplementedError

    @abstractmethod
    async def get_authenticated_user(self) -> str | None:
        """Return current authenticated user if available."""
        raise NotImplementedError

    @abstractmethod
    async def list_models(self) -> list[ModelSelectionOption]:
        """Return available models and reasoning-effort metadata."""
        raise NotImplementedError

    @abstractmethod
    async def create_chat_session(
        self,
        model_id: str,
        reasoning_effort: str | None = None,
    ) -> ConfigChatSessionInterface:
        """Create a model chat session for config-time validation."""
        raise NotImplementedError


class ConfigProviderRegistryInterface(ABC):
    """SDK registry abstraction used by the config TUI."""

    @abstractmethod
    def list_sdks(self) -> list[SdkSelectionOption]:
        """Return available SDK backends for model configuration."""
        raise NotImplementedError

    @abstractmethod
    def create_provider(self, sdk_id: str) -> ConfigModelInterface:
        """Create a provider for the selected SDK backend."""
        raise NotImplementedError
