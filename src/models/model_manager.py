"""Helper class to load and manage available models across SDKs."""

import json
from pathlib import Path
from typing import Any, Callable

from src.benchmark.workspace import BenchmarkWorkspace
from src.models.adapters import ClientLoader
from src.models.model_interface import (
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.models.pipeline import Pipeline



class StateAwareToolRequestHandler(ToolRequestHandler):
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger

    def _path_is_in_workspace(self, workspace: Path, relative: str) -> bool:
        """Check whether a path is inside the workspace"""
        resolved = (workspace / relative).resolve(strict=False)
        ws_resolved = workspace.resolve(strict=True)
        try:
            resolved.relative_to(ws_resolved)
        except ValueError:
            return False
        return True

    def bind_pipeline(self, pipeline: Pipeline) -> None:
        """Bind the current pipeline manager used for permission decisions."""
        self._pipeline = pipeline

    def bind_workspace(self, workspace: Path) -> None:
        """Bind the current workspace root used for path resolution."""
        self._workspace_root = workspace.resolve()

    def _current_workspace_root(self) -> Path | None:
        """Return the workspace root from the pipeline or legacy binding."""
        return self._workspace_root

    def detect_pipeline_state(self) -> str:
        """Detect the current benchmark pipeline stage from the bound pipeline."""
        return self._pipeline.current_stage_name()

    def _allowed_tools_for_state(self) -> set[str]:
        return set(self._pipeline.current_step().tools)

    def _parse_tool_args(self, request: ToolRequest) -> dict[str, Any]:
        args = request.get_arguments()
        if isinstance(args, dict):
            return args
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                return {}
        if isinstance(args, list):
            if len(args) == 1 and isinstance(args[0], dict):
                return args[0]
            if len(args) == 1 and isinstance(args[0], str):
                try:
                    parsed = json.loads(args[0])
                    return parsed if isinstance(parsed, dict) else {}
                except json.JSONDecodeError:
                    return {}
        return {}

    def _resolve_workspace_path(self, rel_or_abs_path: str) -> Path | None:
        workspace_root = self._current_workspace_root()
        if workspace_root is None:
            return None
        candidate = Path(rel_or_abs_path)
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (workspace_root / candidate).resolve()
        )
        try:
            resolved.relative_to(workspace_root)
        except ValueError:
            return None
        return resolved

    def _is_write_allowed(self, relative_path: str) -> bool:
        pipeline = self._pipeline
        if pipeline is not None:
            return pipeline.allows_write_path(relative_path)
        state_name = self.detect_pipeline_state()
        return self._is_write_allowed_for_stage(state_name, relative_path)

    def _paths_from_request(self, request: ToolRequest) -> list[str]:
        """Extract relevant file paths from the tool request arguments based on tool type."""
        # This is a heuristic and can be extended with more tools and argument patterns as needed
        tool_name = request.get_tool_name()
        paths = []
        if tool_name in {"write_file"}:
            args = self._parse_tool_args(request)
            path = args.get("path")
            if isinstance(path, str):
                paths.append(path)
        return paths

    def handle_request(self, request: ToolRequest) -> ToolRequestResult:

        self._logger("StateAwareToolRequestHandler: Handling permission request from client.")
        # Determine whether the requested tool is allowed in the current pipeline stage
        state_name = self._pipeline.current_stage_name()
        tool_name = request.get_tool_name()
        tool_is_allowed = self._pipeline.allows_tool(tool_name)
        #args = self._parse_tool_args(request)
        result = ToolRequestResult()

        self._logger("1")

        if not tool_is_allowed:
            result.kind = ToolRequestResultKind.REJECTED_REQUEST
            result.rules = [
                "Only tools relevant to the current verification pipeline stage are allowed.",
                f"Current stage: {state_name}",
            ]
            result.feedback = f"Denied '{tool_name}'. Use tools relevant to stage '{state_name}'."
            result.message = f"Tool '{tool_name}' is not relevant to stage '{state_name}'."
            result.path = "/"
            self._logger(
                f"Tool permission decision stage={state_name} tool={tool_name} kind={result.kind.value}"
            )
            return result

        self._logger("2")

        tool_paths = self._paths_from_request(request)
        self._logger("7")
        workspace_root = self._current_workspace_root()
        self._logger("2")
        for tool_path in tool_paths:
            self._logger("2")
            resolved = self._resolve_workspace_path(tool_path)
            self._logger("2")
            if resolved is None:
                self._logger("2")
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    "Read/write access is limited to files inside the active benchmark workspace.",
                ]
                result.feedback = f"Denied '{tool_name}' path outside workspace: {tool_path}"
                result.message = "File access outside the benchmark workspace is not allowed."
                result.path = "/"
                self._logger("2")
                return result
            self._logger(f"3: {resolved}")
            if workspace_root is None:
                rel = str(resolved)
            else:
                rel = str(resolved.relative_to(workspace_root))
            if not self._is_write_allowed(rel):
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    f"Writes are restricted by pipeline stage: {state_name}",
                ]
                result.feedback = (
                    f"Denied write to '{rel}' during stage '{state_name}'."
                )
                result.message = "Requested write target is not allowed in the current stage."
                result.path = "/"
                return result

        self._logger("4")

        if tool_is_allowed:
            result.kind = ToolRequestResultKind.ALLOWED_REQUEST
            result.rules = [f"Allowed for current pipeline stage: {state_name}"]
            result.feedback = f"Approved '{tool_name}' for stage '{state_name}'."
            result.message = ""
        result.path = "/"
        self._logger(f"Tool permission decision stage={state_name} tool={tool_name} kind={result.kind.value}")
        self._logger("5")
        return result

class ModelManager():
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger
        self._permission_handler = StateAwareToolRequestHandler(logger)

        clientLoader: ClientLoader = ClientLoader(logger)
        self._clients: dict[str, SDKClient] = clientLoader.get_clients()
        self._session: SDKSession | None = None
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

    def getActiveWorkspace(self):
        return self._workspace_mgr.base_dir

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._permission_handler.bind_pipeline(pipeline)
        self._pipeline = pipeline
        
    def create_workspace(self, name: str, input_type: str = "rust_code",overwrite: bool = False) -> Path:
        ws = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._permission_handler.bind_workspace(ws)
        return ws

    def get_current_pipeline_state(self) -> str:
        if self._pipeline is None:
            raise RuntimeError("Pipeline is not set in ModelManager.")
        """Return the currently detected verification pipeline stage."""
        return self._pipeline.current_stage_name()

    def get_active_session(self) -> Any:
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
