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


class ModelInterface(ABC):
    """Abstract interface for AI models."""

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
    async def generate(self, prompt: str) -> str:
        """
        Generate output text based on the prompt.

        Args:
            prompt: Prompt text to send to the model

        Returns:
            Generated text as a string
        """
        pass

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """
        Get token usage statistics if available.

        Returns:
            Dictionary with token usage info or None
        """
        return None

    def get_tool_factory(self) -> Optional[ToolFactoryInterface[Any, Any]]:
        """Return an optional SDK tool factory used by this model backend."""
        return None

class ToolRequest(ABC):
    """Abstract interface for representing tool call requests by the agent."""

    
    @abstractmethod
    def get_tool_name(self) -> str:
        """Return the name of the tool being requested."""
        pass

    @abstractmethod
    def get_file_name(self) -> Optional[str]:
        """Return the file name associated with the tool request, if any."""
        return None
            
    @abstractmethod
    def get_path(self) -> Optional[str]:
        """Return the file path associated with the tool request, if any."""
        return None
    
    @abstractmethod
    def get_intention(self) -> Optional[str]:
        """Return the intention behind the tool request, if any."""
        return None
    
    @abstractmethod
    def get_command_text(self) -> Optional[str]:
        """Return the command text associated with the tool request, if any."""
        return None
    
    

class ToolRequestResult(ABC):
    """Abstract interface for representing tool request results."""

    @abstractmethod
    def get_rules(self) -> list[Any]:
        """Return a list of rules derived from the tool request result."""
        pass

    @abstractmethod
    def get_feedback(self) -> str:
        """Return optional feedback text for the model based on the tool result."""
        return ""
    
    @abstractmethod
    def get_message(self) -> str:
        """Return an optional message to log or display based on the tool result."""
        return ""
    
    @abstractmethod
    def get_path(self) -> str:
        """Return an optional file path associated with the tool result."""
        return ""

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

class ModelConfiguration(ABC):
    """Abstract interface for model configuration parameters."""

    @abstractmethod
    def get_model_id(self) -> str:
        """Return the identifier of the model to use."""
        pass

    @abstractmethod
    def get_streaming_enabled(self) -> bool:
        """Return whether streaming mode is enabled for the model."""
        return True
    
    @abstractmethod
    def get_system_prompt(self) -> Optional[str]:
        """Return an optional system prompt to guide the model's behavior."""
        return None
    
    @abstractmethod
    def get_tools(self) -> Optional[list[Any]]:
        """Return an optional list of tools to provide to the model."""
        return None
    
    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        """Handle a tool request from the model and return a result."""
        raise NotImplementedError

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


class SessionEventKind(str, Enum):
    """SDK-neutral session event categories consumed by the TUI."""

    MESSAGE_DELTA = "message_delta"
    USAGE = "usage"
    IDLE = "idle"


@dataclass(frozen=True)
class ChatSessionEvent:
    """Normalized streaming event emitted by a chat session."""

    kind: SessionEventKind
    delta_content: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class ConfigChatSessionInterface(ABC):
    """Session abstraction used by the config TUI for quick connectivity checks."""

    @abstractmethod
    def on_event(self, handler: Callable[[ChatSessionEvent], None]) -> None:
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
