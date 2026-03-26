"""Helper class to load and manage available models across SDKs"""

# Load environment
from pathlib import Path
from typing import Any, Callable

from src.benchmark.workspace import BenchmarkWorkspace
from src.models.adapters import ClientLoader
from src.models.model_interface import (
    SDKClient,
    SDKSession,
    SessionConfiguration,
    SDKSessionEvent,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)

class AutoAllowToolRequestHandler(ToolRequestHandler):
    def __init__(self, logger):
        self.logger = logger

    def handle_request(self, request: ToolRequest, logger: Any) -> ToolRequestResult:
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        result.rules = []
        result.feedback = "The tool call was allowed"
        result.message = ""
        result.path = "/"
        logger("Auto-approving tool request: " + str(request.get_tool_name()))
        return result

class ModelManager():
    def __init__(self, logger: Callable[[str], None]):
        self._logger = logger

        self._permission_handler = AutoAllowToolRequestHandler(logger)

        clientLoader: ClientLoader = ClientLoader(logger)
        self._clients: dict[str, SDKClient] = clientLoader.get_clients()
        self._session: SDKSession | None
        self._active_workspace: Path | None = None

        self._workspace_mgr = BenchmarkWorkspace()

    def get_available_clients(self) -> list[str]:
        """Return a list of available client/backend identifiers."""
        return list(self._clients.keys())
    
    def get_available_models(self, client_id: str) -> list[str]:
        """Return a list of available model identifiers for the specified client."""
        client = self._clients.get(client_id)
        if client is None:
            raise RuntimeError(f"Client '{client_id}' is not available.")

        return [client.get_available_models()] if hasattr(client, "get_available_models") else []

    def createWorkspace(self, name: str, input_type: str, overwrite: bool):
        #self._modelManager._active_workspace = ws
        ws: Path = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._active_workspace = ws
        return ws

    def getActiveWorkspace(self):
        return self._active_workspace if hasattr(self, "_active_workspace") else None

    def get_active_session(self) -> Any | None:
        """Return the currently active model session, if one exists."""
        return self._session

    def stop_session(self) -> None:
        """Stop the currently active model session, if one exists."""
        if self._session and hasattr(self._session, "stop"):
            self._session.stop()
        self._session = None

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        """Create and store a new session for the configured backend/client."""
        client_id = session_cfg.get_client_id()
        client = self._clients.get(client_id)
        if client is None:
            raise RuntimeError(f"Client '{client_id}' is not available.")

        session_cfg.permission_handler = self._permission_handler

        await client.create_session(session_cfg)
        self._session = client.get_session()

        #TODO: implement creating and handling sessions in SDKClient adapter
        return

    def add_session_callback(
        self,
        callback: Callable[[SDKSessionEvent], None],
    ) -> Callable[[], None]:
        """Register a callback on the active session and return unsubscribe."""
        session = self.get_active_session()
        if session is None:
            raise RuntimeError("No active session to register callback on.")
        if not hasattr(session, "on"):
            raise RuntimeError("Active session does not support callback registration.")

        unsubscribe = session.on(callback)
        return unsubscribe if callable(unsubscribe) else (lambda: None)