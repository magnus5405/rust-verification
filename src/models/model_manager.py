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
    ModelSelectionOption,
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
    normalize_sdk_client_id,
)
from src.benchmark.pipeline import Pipeline

_GLOBAL_ALLOWED_TOOLS: set[str] = {"skill", "sql"}
_WRITE_TOOL_NAMES: set[str] = {
    "write_file",
    "write",
    "subagent_generate_rust_tests",
    "subagent_write_rust_tests",
    "subagent_write_rust_property_tests",
    "subagent_add_hax_annotations",
}
_PATH_ARGUMENT_KEYS: tuple[str, ...] = (
    "path",
    "fileName",
    "tests_path",
    "unit_tests_path",
    "prop_tests_path",
    "spec_path",
    "src_path",
    "proof_path",
)
_PATH_LIST_ARGUMENT_KEYS: tuple[str, ...] = ("paths", "possiblePaths")


class StateAwareToolRequestHandler(ToolRequestHandler):
    def __init__(
        self, logger: Callable[[str], None], pipeline: Pipeline, workspace_root: Path
    ) -> None:
        self._logger = logger
        self._pipeline: Pipeline = pipeline
        self._workspace_root: Path = workspace_root

    def _path_is_in_workspace(self, relative: str) -> bool:
        """Check whether a path is inside the workspace"""
        if self._workspace_root is None:
            raise ValueError("Workspace root is not set for path resolution.")
        resolved = (self._workspace_root / relative).resolve(strict=False)
        ws_resolved = self._workspace_root.resolve(strict=False)
        try:
            resolved.relative_to(ws_resolved)
        except ValueError:
            return False
        return True

    def bind_workspace(self, workspace: Path) -> None:
        """Bind the current workspace root used for path resolution."""
        self._workspace_root = workspace.resolve()

    def set_logger(self, logger: Callable[[str], None]) -> None:
        """Update the sink used for permission decision logging."""
        self._logger = logger

    def _current_workspace_root(self) -> Path | None:
        """Return the workspace root from the pipeline or legacy binding."""
        return self._workspace_root

    def _allowed_tools_for_state(self) -> set[str]:
        return set(self._pipeline.current_allowed_tools())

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

    def _workspace_relative_path(self, rel_or_abs_path: str) -> str | None:
        resolved = self._resolve_workspace_path(rel_or_abs_path)
        workspace_root = self._current_workspace_root()
        if resolved is None or workspace_root is None:
            return None
        return str(resolved.relative_to(workspace_root)).replace("\\", "/")

    def _is_write_allowed(self, relative_path: str) -> bool:
        return self._pipeline.allows_write_path(relative_path)

    def _is_write_tool(self, name: str) -> bool:
        return name in _WRITE_TOOL_NAMES

    def _paths_from_request(self, request: ToolRequest) -> list[str]:
        """Extract relevant file paths from the tool request arguments."""
        paths = []

        args = self._parse_tool_args(request)
        for key in _PATH_ARGUMENT_KEYS:
            path = args.get(key)
            if isinstance(path, str):
                paths.append(path)
        for key in _PATH_LIST_ARGUMENT_KEYS:
            path_values = args.get(key)
            if isinstance(path_values, list):
                paths.extend(path for path in path_values if isinstance(path, str))
        return paths

    def _log_request_result(
        self,
        *,
        state_name: str,
        tool_name: str,
        result: ToolRequestResult,
        detail: str,
    ) -> None:
        self._logger(
            "Tool permission decision "
            f"stage={state_name} tool={tool_name} kind={result.kind.value} "
            f"detail={detail} feedback={result.feedback!r} message={result.message!r}"
        )

    def handle_request(
        self,
        request: ToolRequest,
        logger: Callable[[str], None] | None = None,
    ) -> ToolRequestResult:
        # Determine whether the requested tool is allowed in the current pipeline stage
        del logger
        tool_name = request.get_tool_name()
        state_name = self._pipeline.current_stage_name()
        tool_is_allowed = (tool_name in self._allowed_tools_for_state()) or (
            tool_name in _GLOBAL_ALLOWED_TOOLS
        )
        result = ToolRequestResult()

        self._logger(f"Handling tool permission request stage={state_name} tool={tool_name}")

        if not tool_is_allowed:
            result.kind = ToolRequestResultKind.REJECTED_REQUEST
            result.rules = [
                "Only tools relevant to the current verification pipeline stage are allowed.",
                f"Current stage: {state_name}",
            ]

            allowed_tools_for_stage = sorted(self._allowed_tools_for_state())
            allowed_tools_string = (
                f"Allowed tools for stage '{state_name}': {', '.join(allowed_tools_for_stage)}."
            )

            result.feedback = f"Denied '{tool_name}'. Use tools relevant to stage '{state_name}'. The allowed tools for the current pipeline stage are: {allowed_tools_string}"
            result.message = f"Tool '{tool_name}' is not relevant to stage '{state_name}'."
            result.path = "/"
            self._log_request_result(
                state_name=state_name,
                tool_name=tool_name,
                result=result,
                detail="tool_not_allowed_for_stage",
            )
            return result

        tool_paths = request.get_arguments().paths

        if tool_paths:
            self._logger(f"Validating {len(tool_paths)} request path(s) for tool={tool_name}")
        else:
            self._logger(f"No request file paths to validate for tool={tool_name}")

        for tool_path in tool_paths:
            workspace_relative_path = self._workspace_relative_path(tool_path)
            if workspace_relative_path is None:
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    "Read/write access is limited to files inside the active benchmark workspace.",
                ]
                result.feedback = f"Denied '{tool_name}' path outside workspace: {tool_path}"
                result.message = "File access outside the benchmark workspace is not allowed."
                result.path = "/"
                self._log_request_result(
                    state_name=state_name,
                    tool_name=tool_name,
                    result=result,
                    detail=f"path_outside_workspace path={tool_path!r}",
                )
                return result
            elif self._is_write_tool(tool_name) and not self._is_write_allowed(
                workspace_relative_path
            ):
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    f"Writes are restricted by pipeline stage: {state_name}",
                ]
                result.feedback = f"Denied write to '{tool_path}' during stage '{state_name}'."
                result.message = "Requested write target is not allowed in the current stage."
                result.path = "/"
                self._log_request_result(
                    state_name=state_name,
                    tool_name=tool_name,
                    result=result,
                    detail=f"write_path_not_allowed path={tool_path!r}",
                )
                return result

        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        result.rules = [f"Allowed for current pipeline stage: {state_name}"]
        result.feedback = f"Approved '{tool_name}' for stage '{state_name}'."
        result.message = ""
        result.path = "/"
        self._log_request_result(
            state_name=state_name,
            tool_name=tool_name,
            result=result,
            detail="allowed",
        )
        return result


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
        if self._session is None:
            raise RuntimeError(f"Client '{client_id}' did not return an active session.")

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
