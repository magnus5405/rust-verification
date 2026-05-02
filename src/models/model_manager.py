"""Helper class to load and manage available models across SDKs."""

from pathlib import Path
from typing import Any, Callable


from src.benchmark.workspace import BenchmarkWorkspace
from src.models.adapters import ClientLoader
from src.models.model_interface import (
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    ModelSelectionOption,
    SessionConfiguration,
    normalize_sdk_client_id,
)
from src.benchmark.pipeline import Pipeline
from src.models.request_handler import StateAwareToolRequestHandler

class ModelManager:
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger

        clientLoader: ClientLoader = ClientLoader(logger)
        self._clients: dict[str, SDKClient] = clientLoader.get_clients()
        self._session: SDKSession | None = None
        self._active_client_id: str | None = None
        self._active_workspace: Path | None = None
        self._workspace_mgr = BenchmarkWorkspace()
        self._pipeline: Pipeline | None = None
        self._permission_handler: StateAwareToolRequestHandler | None = None

    def get_available_clients(self) -> list[str]:
        """Return a list of available client/backend identifiers."""
        return list(self._clients.keys())

    def get_client(self, client_id: str) -> SDKClient:
        """Return a configured backend client by identifier."""
        normalized = normalize_sdk_client_id(client_id)
        client = self._clients.get(normalized)
        if client is None:
            raise RuntimeError(f"Client '{normalized}' is not available.")
        return client

    async def start_client(self, client_id: str) -> None:
        """Start backend resources for a specific client."""
        await self.get_client(client_id).start()

    async def stop_client(self, client_id: str) -> None:
        """Stop backend resources for a specific client."""
        await self.get_client(client_id).stop()

    async def list_models(self, client_id: str) -> list[ModelSelectionOption]:
        """Return available models for the specified backend."""
        return await self.get_client(client_id).list_models()

    async def get_authenticated_user(self, client_id: str) -> str | None:
        """Return the authenticated user for the specified backend."""
        return await self.get_client(client_id).get_authenticated_user()

    def get_available_models(self, client_id: str) -> list[str]:
        """Return a list of available model identifiers for the specified client."""
        client = self._clients.get(client_id)
        if client is None:
            raise RuntimeError(f"Client '{client_id}' is not available.")

        return [client.get_available_models()] if hasattr(client, "get_available_models") else []

    def getActiveWorkspace(self) -> Path | None:
        return self._active_workspace

    def set_pipeline(self, pipeline: Pipeline) -> None:
        benchmark_workspace = pipeline.get_workspace()
        self._permission_handler = StateAwareToolRequestHandler(
            self._logger, pipeline, benchmark_workspace
        )
        self._pipeline = pipeline

    def create_workspace(
        self,
        name: str,
        input_type: str = "rust_code",
        verification_method: str = "aeneas",
        overwrite: bool = False,
    ) -> Path:
        ws = self._workspace_mgr.create(
            name,
            input_type=input_type,
            verification_method=verification_method,
            overwrite=overwrite,
        )
        self._active_workspace = ws
        if self._permission_handler is not None:
            self._permission_handler.bind_workspace(ws)
        return ws

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        if self._permission_handler is None:
            raise RuntimeError("Permission handler is not configured; set a pipeline first.")
        return self._permission_handler

    def set_permission_logger(self, logger: Callable[[str], None]) -> None:
        """Route permission decision logs to the active benchmark log sink."""
        if self._permission_handler is not None:
            self._permission_handler.set_logger(logger)

    def get_active_session(self) -> Any:
        """Return the currently active model session, if one exists."""
        return self._session

    async def stop_session(self) -> None:
        """Stop the currently active model session, if one exists."""
        active_client_id = self._active_client_id
        active_session = self._session
        self._active_client_id = None
        self._session = None
        if active_session is None and active_client_id is None:
            return

        if active_session is not None:
            await active_session.abort()
            return

        if active_client_id is None:
            return

        client = self._clients.get(active_client_id)
        if client is None:
            return

        await client.stop_session()

    async def create_session(self, session_cfg: SessionConfiguration) -> None:
        """Create and store a new session for the configured backend/client."""
        client_id = session_cfg.get_client_id()
        client = self.get_client(client_id)

        if session_cfg.get_config_directory() is None:
            ws = self.getActiveWorkspace()
            if ws is None and self._pipeline is not None:
                ws = self._pipeline.get_workspace()
            if ws is not None:
                session_cfg.set_config_directory(ws / "agent")

        if getattr(session_cfg, "get_working_directory", None) is not None:
            get_working_directory = session_cfg.get_working_directory
        else:
            get_working_directory = None
        if callable(get_working_directory) and get_working_directory() is None:
            ws = self.getActiveWorkspace()
            if ws is None and self._pipeline is not None:
                ws = self._pipeline.get_workspace()
            if ws is not None and hasattr(session_cfg, "set_working_directory"):
                session_cfg.set_working_directory(ws)

        if self._permission_handler is not None:
            session_cfg.permission_handler = self._permission_handler

        created_session = await client.create_session(session_cfg)
        self._session = created_session or client.get_session()
        self._active_client_id = client_id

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
