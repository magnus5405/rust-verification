from copilot import PermissionRequest, PermissionRequestResult
from model_manager import ToolRequestHandler, ToolRequest, ToolRequestResult
#from model_interface import ModelInterface, ModelConfiguration
from typing import Callable

from src.agent.sdk.copilot import CopilotClientImpl
from src.models.model_interface import SDKClient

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

def CopilotClientAdapter(client: CopilotClientImpl) -> SDKClient:
    """Adapter to convert the CopilotClient implementation to our generic Client interface"""
    pass