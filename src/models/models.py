"""Helper class to load and manage available models across SDKs"""

# Load environment
import json
import os
from pathlib import Path
from rich.markup import escape

from copilot import CopilotClient
import urllib
class ModelManager():
    def __init__(self, logger):
        self.logger = logger
        copilotClient = self.init_copilot_client()
        opencodeClient: None = self.init_opencode_client()
     
     
    def init_opencode_client() -> None:
        #TODO: implement OpenCode client initialization
        pass

    
    def _fetch_github_user(token: str) -> str | None:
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