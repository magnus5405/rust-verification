"""Model and SDK tool interfaces for AI code generation and configuration."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Generic, Optional, TypeVar

ToolT = TypeVar("ToolT")
ToolStateT = TypeVar("ToolStateT")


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
    def __init__(self, model_name: str, config: Optional[Dict] = None):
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

    @abstractmethod
    def get_tool_factory(self) -> Optional[ToolFactoryInterface[Any, Any]]:
        """Return an optional SDK tool factory used by this model backend."""
        return None

    @abstractmethod
    def create_session(self, session_cfg: "SessionConfiguration") -> None:
        """Create and store a backend session using the provided configuration."""
        raise NotImplementedError

    @abstractmethod
    def stop_session(self) -> None:
        """Stop and clear any currently active backend session."""
        raise NotImplementedError

    @abstractmethod
    def get_session(self) -> "SDKSession | None":
        """Return the currently active backend session, if any."""
        raise NotImplementedError

class SDKSession(ABC):
    """Abstract interface for an interactive model session"""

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
    async def send_and_wait(
        self,
        payload: dict[str, Any],
        timeout: int | None = None,
    ) -> None:
        """Send payload to the model session and wait until processing is complete."""
        raise NotImplementedError


class SDKSessionEventType(str, Enum):
    """SDK-neutral stream event types consumed by benchmark/config TUIs."""
    ASSISTANT_USAGE = "assistant_usage"
    ASSISTANT_TURN_START = "assistant_turn_start"
    ASSISTANT_TURN_END = "assistant_turn_end"
    ASSISTANT_REASONING_DELTA = "assistant_reasoning_delta"
    ASSISTANT_REASONING = "assistant_reasoning"
    TOOL_EXECUTION_START = "tool_execution_start"
    TOOL_EXECUTION_COMPLETE = "tool_execution_complete"
    TOOL_EXECUTION_PROGRESS = "tool_execution_progress"
    SESSION_ERROR = "session_error"
    SESSION_WARNING = "session_warning"
    SESSION_INFO = "session_info"
    SESSION_COMPACTION_START = "session_compaction_start"
    SESSION_COMPACTION_COMPLETE = "session_compaction_complete"
    ASSISTANT_MESSAGE_DELTA = "assistant_message_delta"
    ASSISTANT_INTENT = "assistant_intent"
    SUBAGENT_STARTED = "subagent_started"
    SUBAGENT_COMPLETED = "subagent_completed"
    SUBAGENT_FAILED = "subagent_failed"
    SESSION_IDLE = "session_idle"


@dataclass(frozen=True)
class SDKSessionEvent:
    """Normalized event object with the same shape used by TUI stream callbacks."""

    type: SDKSessionEventType
    data: Any = None

class ToolRequest():
    name: str

    tool_call_id: str

    arguments: Any = None

    intention_summary: str | None = None

    tool_title: str | None = None


    def get_tool_name(self) -> str:
        return self.name

    def get_tool_call_id(self) -> Optional[str]:
        """Unique identifier for the tool call"""
        return self.tool_call_id
            
    def get_arguments(self) -> Optional[str]:
        """Arguments to pass to the tool, format depends on the tool used"""
        return self.arguments
    
    def get_intention_summary(self) -> Optional[str]:
        """Return the intention behind the tool request, if any."""
        return self.intention_summary
    
    def get_tool_title(self) -> Optional[str]:
        """Human-readable display title for the tool"""
        return self.tool_title
    

class ToolRequestResult():
    kind: str = ""
    rules: list = []
    feedback: str = ""
    message: str = ""
    path: str = ""

    def get_kind(self) -> list[Any]:
        """Return a list of categories describing the nature of the result."""
        return self.kind

    def get_rules(self) -> list[Any]:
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
    async def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        """
        Handle a model request.

        Args:
            request: The tool request to handle

        Returns:
            The result of the tool request
        """
        pass

class SessionConfiguration():
    client: str = ""
    model: str = "",
    streaming: bool = False,
    system_prompt: str = "",
    tools: list = [],
    permission_handler: Callable[[ToolRequest], ToolRequestResult] = None,
    reasoning_effort: str = "",

    def get_client_id(self) -> str:
        """Return the identifier of the client/backend to use for the session."""
        return self.client

    def get_model_id(self) -> str:
        """Return the identifier of the model to use."""
        return self.model

    def get_streaming_enabled(self) -> bool:
        """Return whether streaming mode is enabled for the model."""
        return self.streaming
    
    def get_system_prompt(self) -> str:
        """Return an optional system prompt to guide the model's behavior."""
        return self.system_prompt
    
    def get_tools(self) -> list[Any]:
        """Return an optional list of tools to provide to the model."""
        return self.tools
    
    def get_permission_handler(self) -> Callable[[ToolRequest], ToolRequestResult]:
        """Return an optional permission handler for model tool requests."""
        return self.permission_handler
    
    def get_reasoning_effort(self) -> str:
        return self.reasoning_effort

# Configuration model interfaces for TUI-driven model selection and testing


@dataclass(frozen=True)
class ModelSelectionOption:
    """Configurable model option shown in the configuration UI."""

    id: str
    name: str
    supported_reasoning_efforts: list[str] = field(default_factory=list)
    default_reasoning_effort: str | None = None


@dataclass(frozen=True)
class SdkSelectionOption:
    """Configurable SDK option shown in the configuration UI."""
    id: str
    name: str

class SDKClientKind(str, Enum):
    COPILOT_CLIENT = "copilot"
    OPENCODE_CLIENT = "opencode"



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
