"""Helper class to load and manage available models across SDKs"""

# Load environment
from typing import Optional
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.adapters import CopilotClientAdapter
from src.models.model_interface import SDKClient, ToolRequestHandler, ToolRequest, ToolRequestResult

class AutoAllowToolRequestHandler(ToolRequestHandler):
        async def handle_request(self, request: ToolRequest) -> ToolRequestResult:
            name = request.get_tool_name()
            self._bench_log(f"Tool call permission request: {name}")
            result = ToolRequestResult()
            result.kind = "approved"
            result.rules = []
            result.feedback = "The tool call was allowed"
            result.message = ""
            result.path = "/"
            self._bench_log(f"Tool call request result: {result.kind}")
            
            return result

class ModelManager():
    def __init__(self, logger):
        self.logger = logger
        copilotClient = self.init_copilot_client()
        adaptedCopilotClient = CopilotClientAdapter(copilotClient) if copilotClient else None
        
        _opencodeClient: None = self.init_opencode_client()
        adaptedOpencodeClient: None = None #TODO: create OpenCodeClientAdapter when OpenCode support is implemented
        
        self._clients: dict[str, SDKClient | None] = {}
        self._clients["copilot"] = adaptedCopilotClient
        self._clients["opencode"] = adaptedOpencodeClient

        self._workspace_mgr = BenchmarkWorkspace()
     
     


    def _get_models(self) -> list[str]:
        models = []
        if self._client:
            models.append(self._client.model_name)
        return models

    
    def createWorkspace(self, name: str, input_type: str, overwrite: bool) -> BenchmarkWorkspace:
        #self._modelManager._active_workspace = ws
        ws = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._active_workspace = ws
        return ws
    
    def getActiveWorkspace(self) -> BenchmarkWorkspace | None:
        return self._active_workspace if hasattr(self, "_active_workspace") else None
    
    def startSession(self, clientDescriptor: str, modelDescriptor: str, reasoningEffort: Optional[str]):
        client = self._clients.get(clientDescriptor)
        if client is None:
            self.logger(f"Model '{modelDescriptor}' is not available.")
            return
        
        session = client.create_session({
            "model": modelDescriptor,
            "reasoning_effort": reasoningEffort,
        })
        self._session = session
        self.logger(f"Started session with model '{modelDescriptor}' on client '{clientDescriptor}' with reasoning effort '{reasoningEffort}'.")