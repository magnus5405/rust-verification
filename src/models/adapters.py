from typing import Any, Callable, Dict, Optional, Literal, TYPE_CHECKING

from pathlib import Path
from copilot import PermissionRequest, PermissionRequestResult

from src.models.model_interface import (
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SessionConfiguration,
    ToolRequestHandler,
    ToolRequest,
    ToolRequestResult,
    ToolRequestResultKind,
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

def CopilotRequestHandler(requestHandler: ToolRequestHandler, logger: Callable[[str], None]) -> Callable[[PermissionRequest, dict[str, str]], PermissionRequestResult]:
    """Adapter to convert a generic ToolRequestHandler into a Copilot permission request handler."""
    def _handler(
        copilot_request: PermissionRequest,
        context: dict[str, str],
    ) -> PermissionRequestResult:
        #Use the logger to log the incoming permission request and context
        logger(f"Received Copilot permission request: {copilot_request.tool_name} with context: {context}")
        #log the type of the received object
        logger(f"Type of copilot_request: {type(copilot_request)}")
        #log all attributes of the PermissionRequest object
        for attr in dir(copilot_request):
            if not attr.startswith("_") and not callable(getattr(copilot_request, attr)):
                logger(f"PermissionRequest attribute: {attr} = {getattr(copilot_request, attr)}")
        #log all keys and values in the input dictionary 'context'
        for key, value in context.items():
            logger(f"Context key: {key}, value: {value}")
        #Get field values from the Copilot request and convert to our generic ToolRequest format
        logger(f"{copilot_request.tool_name}")
        logger(f"{copilot_request.tool_call_id}")
        logger(f"{copilot_request.args}")
        logger(f"{copilot_request.tool_description}")
        logger(f"{copilot_request.full_command_text}")
        if copilot_request.tool_name is None:
            tool_name = ""
        else:
            tool_name = copilot_request.tool_name

        if copilot_request.tool_call_id is None:
            tool_call_id = ""
        else:
            tool_call_id = copilot_request.tool_call_id

        tool_request = ToolRequest(
            name=tool_name,
            tool_call_id=tool_call_id,
            arguments=copilot_request.args,
            intention_summary=copilot_request.tool_description,
            tool_title="",
        )
        logger("b}")
        #Call the provided request handler and convert the result back to Copilot format
        result: ToolRequestResult = requestHandler.handle_request(tool_request, logger)
        logger("b")
        #log the type of the result object returned by the request handler
        logger(f"Result from request handler: {result}")
        #log all attributes of the ToolRequestResult object returned by the request handler
        logger(f"ToolRequestResult from handler: {result}")
        for attr in dir(result):
            if not attr.startswith("_") and not callable(getattr(result, attr)):
                logger(f"ToolRequestResult attribute: {attr} = {getattr(result, attr)}")

        copilot_kind: Literal['approved', 'denied-by-rules']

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
        
        copilot_result = PermissionRequestResult(
            kind=copilot_kind,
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
    def __init__(self, logger: Callable[[str], None]):
        self.logger = logger
        self.initializedClients = {}

        copilotSDKClient = self.load_copilot_client(logger)
        if copilotSDKClient is not None:
            self.initializedClients["copilot"] = copilotSDKClient

        #TODO: implement Opencode
        #opencodeSDKClient = self.load_opencode_client()
        #if opencodeSDKClient is not None:
        #    self.initializedClients["opencode"] = opencodeSDKClient

    def get_clients(self) -> dict[str, SDKClient]:
        return self.initializedClients

    
    def load_copilot_client(self, logger: Callable[[str], None]) -> SDKClient:
        copilotClientImpl = CopilotClientImpl()
        return self.CopilotClientAdapter(copilotClientImpl, logger)

    def load_opencode_client(self) -> SDKClient:
        """Load the OpenCode client and adapt it to our SDKClient interface."""
        raise NotImplementedError("Opencode client is not implemented.")

    def OpencodeClientAdapter(self, client: OpencodeClientImpl) -> SDKClient:
        #TODO: OpenCode adapter to SDKClient class
        raise NotImplementedError("Opencode client is not implemented")

    def CopilotClientAdapter(self, client: CopilotClientImpl, logger) -> SDKClient:
        """Adapter to convert the CopilotClientImpl to our generic SDKClient interface."""
        return _CopilotClientAdapterImpl(client, logger)


class _CopilotClientAdapterImpl(SDKClient):
    """Adapter wrapping CopilotClientImpl to expose SDKClient interface."""

    def __init__(self, copilot_impl: CopilotClientImpl, logger: Any) -> None:
        """Initialize adapter with a CopilotClientImpl instance.

        Args:
            copilot_impl: The underlying Copilot client implementation
        """
        self._impl = copilot_impl
        self._session: SDKSession | None = None
        self.logger = logger
        super().__init__(model_name=copilot_impl.model_name, config=copilot_impl.config)

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """Delegate token usage to the underlying implementation."""
        return self._impl.get_token_usage()

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        """Create a new Copilot session with the given configuration.

        Args:
            session_cfg: Configuration for the new session
        """
        #TODO: adapt tools to Copilot format
        #copilot_tools = CopilotToolAdapter.adapt_tools(session_cfg.tools)

        try:
            assert session_cfg.permission_handler is not None
        except AssertionError:
            raise RuntimeError("Attempt to create a session without a permission handler")

        copilot_config_dict = {
            "tools": session_cfg.tools,
            "reasoning_effort": session_cfg.reasoning_effort,
            "system_prompt": session_cfg.system_prompt,
            "user_prompt": session_cfg.user_prompt,
            "model": session_cfg.model,
            "streaming": session_cfg.streaming,
            "on_permission_request": CopilotRequestHandler(session_cfg.permission_handler, self.logger)
        }
        
        copilot_session = await self._impl.create_session(copilot_config_dict)
        self._session = _CopilotSessionAdapterImpl(copilot_session)

    def stop_session(self) -> None:
        """Stop and clear the active Copilot session, if one exists."""
        if self._session is not None and hasattr(self._session, "stop"):
            self._session.stop()  # type: ignore[attr-defined]
        self._session = None

    def get_session(self) -> SDKSession | None:
        """Return the active Copilot session adapter, if one exists."""
        return self._session
    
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