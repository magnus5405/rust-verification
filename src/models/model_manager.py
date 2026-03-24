"""Helper class to load and manage available models across SDKs"""

# Load environment
import json
import os
from pathlib import Path
from rich.markup import escape
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.adapters import CopilotClientAdapter
from src.models.model_interface import SDKClient, ToolRequestHandler, ToolRequest, ToolRequestResult

from copilot import CopilotClient
import urllib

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
     
     
    def init_opencode_client(self) -> None:
        #TODO: implement OpenCode client initialization
        pass

    def _get_models(self) -> list[str]:
        models = []
        if self._client:
            models.append(self._client.model_name)
        return models

    
    def _fetch_github_user(self, token: str) -> str | None:
        req = urllib.request.Request(
            "https://api.github.com/user",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read())
                login = data.get("login")
                return login if isinstance(login, str) else None
        except Exception:
            return None

    def init_copilot_client(self) -> CopilotClient | None:
        try:
            from dotenv import load_dotenv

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
        self.logger(f"· model: [b]{escape(model_label)}[/b]")
        return client
    
    def createWorkspace(self, name: str, input_type: str, overwrite: bool) -> BenchmarkWorkspace:
        #self._modelManager._active_workspace = ws
        ws = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._active_workspace = ws
        return ws
    
    def getActiveWorkspace(self) -> BenchmarkWorkspace | None:
        return self._active_workspace if hasattr(self, "_active_workspace") else None