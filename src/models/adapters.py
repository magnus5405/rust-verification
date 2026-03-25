from copilot import PermissionRequest, PermissionRequestResult
from src.models.model_interface import (
    ToolRequestHandler,
    ToolRequest,
    ToolRequestResult,
    SDKClient,
)

from typing import Any, Callable

from src.agent.sdk.copilot import CopilotClientImpl
from src.agent.sdk.opencode import OpencodeClientImpl

"""Classes adapting the Copilot SDK to our internal model interface."""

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

def OpencodeRequestHandler(requestHandler: ToolRequestHandler) -> Callable[Any, Any]:
    #TODO: implement adapter for tool use requests in OpenCode
    def _handler(Any) -> Any:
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
        """Adapter to convert the CopilotClient implementation to our generic Client interface"""
        #TODO: implement adapting to SDKClient
        return None