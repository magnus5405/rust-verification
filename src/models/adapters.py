from typing import Any, Callable, Dict, Optional, TYPE_CHECKING

from pathlib import Path
from copilot import PermissionRequest, PermissionRequestResult
import yaml

from src.models.model_interface import (
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SessionConfiguration,
    ToolRequestHandler,
    ToolRequest,
    ToolRequestResult,
    SDKClient,
)
from src.agent.sdk.copilot import CopilotClientImpl
from src.agent.sdk.opencode import OpencodeClientImpl

"""Classes adapting the Copilot SDK to our internal model interface."""

if TYPE_CHECKING:
    from copilot.types import SessionEvent

# Copilot model config written by the config TUI.
COPILOT_CFG_PATH = (Path(__file__).resolve().parent.parent / "copilot" / "config.yaml").resolve()


def _adapt_copilot_session_event(event: Any) -> SDKSessionEvent | None:
    """Convert a Copilot SessionEvent into an SDKSessionEvent.

    Returns None for unknown/unsupported event types.
    """
    raw_type = getattr(event, "type", None)
    try:
        event_type = SDKSessionEventType(getattr(raw_type, "value", raw_type))
    except ValueError:
        return None

    return SDKSessionEvent(type=event_type, data=getattr(event, "data", None))

def CopilotRequestHandler(requestHandler: ToolRequestHandler) -> Callable[[PermissionRequest, dict[str, str]], PermissionRequestResult]:
    """Adapter to convert a generic ToolRequestHandler into a Copilot permission request handler."""
    def _handler(
        copilot_request: PermissionRequest,
        context: dict[str, str],
    ) -> PermissionRequestResult:
        #Get field values from the Copilot request and convert to our generic ToolRequest format
        tool_request = ToolRequest(
            name=copilot_request.tool_name,
            tool_call_id=copilot_request.tool_call_id,
            arguments=copilot_request.args,
            intention_summary=copilot_request.intention,
            tool_title=copilot_request.full_command_text,
        )
        #Call the provided request handler and convert the result back to Copilot format
        result: ToolRequestResult = requestHandler.handle_request(tool_request)
        copilot_result = PermissionRequestResult(
            kind=result.get_kind(),
            rules=result.get_rules(),
            feedback=result.get_feedback(),
            message=result.get_message(),
            path=result.get_path(),
        )
        return copilot_result
        
    return _handler

def OpencodeRequestHandler(requestHandler: ToolRequestHandler) -> Callable[[Any], Any]:
    #TODO: implement adapter for tool use requests in OpenCode
    def _handler(request: Any) -> Any:
        del request
        return None
    return _handler

class ClientLoader():
    """Helper class to load and adapt clients from different SDKs into a common interface."""
    def __init__(self, logger, requestHandler: ToolRequestHandler):
        self.logger = logger
        self.requestHandler = requestHandler
        self.initializedClients = {}

        copilotSDKClient = self.load_copilot_client(requestHandler)
        if copilotSDKClient is not None:
            self.initializedClients["copilot"] = copilotSDKClient

        opencodeSDKClient = self.load_opencode_client(requestHandler)
        if opencodeSDKClient is not None:
            self.initializedClients["opencode"] = opencodeSDKClient

    def get_clients(self) -> dict[str, SDKClient]:
        return self.initializedClients

    
    def load_copilot_client(self, request_handler: ToolRequestHandler) -> SDKClient:
        """Load the Copilot client and adapt it to our SDKClient interface."""
        if COPILOT_CFG_PATH.exists():
            with open(COPILOT_CFG_PATH) as f:
                return yaml.safe_load(f) or {}
        """try:
            load_dotenv(str(Path(__file__).resolve().parent.parent.parent / ".env"))
        except ImportError:
            pass

        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            self.logger("\n[red]✘ GITHUB_TOKEN not found.[/red]  \nAdd it to [b].env[/b] in the project root.")
            return

        # Start SDK - CopilotClient reads token from environment and validates auth
        try:
            client = CopilotClient()
            client.start()
        except Exception as exc:
            self.logger(f"\n[red]✘ Failed to start Copilot: {escape(str(exc))}[/red]")
            return

        # Get GitHub username for display
        user = self._fetch_github_user(token) or "token"

        # Read model config from the already-initialised client (avoids
        # showing "default" when config.yaml exists but was just created).
        self._model_id = self._client.model_name
        self._reasoning = self._client._reasoning_effort

        model_label = self._model_id
        self.logger(f"[green]✔[/green] Authenticated as [b]{escape(user)}[/b]  ")
        self.logger(f"· model: [b]{escape(model_label)}[/b]")"""
        return None

    def load_opencode_client(self, request_handler: ToolRequestHandler) -> SDKClient:
        """Load the OpenCode client and adapt it to our SDKClient interface."""
        return None

    def OpencodeClientAdapter(self, client: OpencodeClientImpl) -> SDKClient:
        #TODO: OpenCode adapter to SDKClient class
        return None

    def CopilotClientAdapter(self, client: CopilotClientImpl) -> SDKClient:
        """Adapter to convert the CopilotClientImpl to our generic SDKClient interface."""
        return _CopilotClientAdapterImpl(client)


class _CopilotClientAdapterImpl(SDKClient):
    """Adapter wrapping CopilotClientImpl to expose SDKClient interface."""

    def __init__(self, copilot_impl: CopilotClientImpl, permission_handler) -> None:
        """Initialize adapter with a CopilotClientImpl instance.

        Args:
            copilot_impl: The underlying Copilot client implementation
        """
        self._impl = copilot_impl
        self._permission_handler = permission_handler
        super().__init__(model_name=copilot_impl.model_name, config=copilot_impl.config)

    async def generate(self, prompt: str) -> str:
        """Generate text using the Copilot session-based interface.

        Note: This wraps the session-oriented Copilot client, so direct
        generation is not the primary interface. Use create_session() instead.

        Args:
            prompt: Prompt text to send

        Returns:
            Generated text (empty string if using sessions)
        """
        # CopilotClientImpl requires session-based interaction, not direct generation
        # This method is provided for SDKClient interface compatibility only
        return ""

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """Delegate token usage to the underlying implementation."""
        return self._impl.get_token_usage()

    async def start(self) -> None:
        """Start the underlying Copilot SDK and authenticate."""
        return await self._impl.start()

    async def stop(self) -> None:
        """Stop the underlying Copilot SDK."""
        return await self._impl.stop()

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession:
        """Create a new Copilot session with the given configuration.

        Args:
            session_cfg: Configuration for the new session

        Returns:
            An SDKSession instance wrapping the Copilot session
        """
        copilot_config_dict = {
            "system_prompt": session_cfg.system_prompt,
            "user_prompt": session_cfg.user_prompt,
            "agent_name": session_cfg.agent_name,
            "permission_handler": self._permission_handler
        }
        
        copilot_session = self._impl.create_session(copilot_config_dict)

        return _CopilotSessionAdapterImpl(copilot_session)
    
class _CopilotSessionAdapterImpl(SDKSession):
    """Adapter wrapping a Copilot session to expose SDKSession interface."""

    def __init__(self, copilot_session: Any) -> None:
        """Initialize adapter with a Copilot session instance."""
        self._session = copilot_session

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        """Register a callback for streaming events from the Copilot session."""

        def _on_copilot_event(event: "SessionEvent") -> None:
            adapted = _adapt_copilot_session_event(event)
            if adapted is not None:
                handler(adapted)

        unsubscribe = self._session.on(_on_copilot_event)
        return unsubscribe if callable(unsubscribe) else (lambda: None)

    async def send_message(self, message: str) -> None:
        """Send a message to the Copilot session."""
        await self.send_and_wait({"prompt": message})

    async def send_and_wait(self, payload: dict[str, Any], timeout: int | None = None) -> None:
        """Send payload to the Copilot session and wait for completion."""
        if timeout is None:
            await self._session.send_and_wait(payload)
            return
        await self._session.send_and_wait(payload, timeout=timeout)

    async def receive_message(self) -> str:
        """Receive a message from the Copilot session.

        Note: The Copilot session interface may not support direct receive,
        so this is a placeholder for compatibility with SDKSession.
        """
        return ""