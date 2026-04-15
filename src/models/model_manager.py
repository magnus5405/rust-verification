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
from src.benchmark.pipeline import Pipeline



class StateAwareToolRequestHandler(ToolRequestHandler):
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger
        self._pipeline: Pipeline | None = None
        self._pipeline_state: Any | None = None
        self._workspace_root: Path | None = None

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

    def bind_pipeline(self, pipeline: Pipeline) -> None:
        """Bind the current pipeline manager used for permission decisions."""
        self._pipeline = pipeline
        self._pipeline_state = None
        self._workspace_root = pipeline.workspace_root

    def bind_pipeline_state(self, pipeline_state: Any) -> None:
        """Bind a legacy state object and infer stage permissions from its flags."""
        self._pipeline = None
        self._pipeline_state = pipeline_state

    def bind_workspace(self, workspace: Path) -> None:
        """Bind the current workspace root used for path resolution."""
        self._workspace_root = workspace.resolve()

    def _current_workspace_root(self) -> Path | None:
        """Return the workspace root from the pipeline or legacy binding."""
        return self._workspace_root

    def detect_pipeline_state(self) -> str:
        """Detect the current benchmark pipeline stage from the bound state."""
        if self._pipeline is not None:
            stage_name = self._pipeline.current_stage_name() or "build"
            legacy_stage = self._detect_legacy_pipeline_state(self._pipeline)
            if stage_name != "build":
                return stage_name
            if legacy_stage != "build":
                return legacy_stage
            return stage_name

        state = self._pipeline_state
        return self._detect_legacy_pipeline_state(state)

    def _detect_legacy_pipeline_state(self, state: Any | None) -> str:
        if state is None:
            return "build"
        if not bool(getattr(state, "build_passed", False)):
            return "build"
        if not bool(getattr(state, "tests_passed_once", False)):
            return "testing"
        if not bool(getattr(state, "hax_annotations_present_once", False)):
            return "hax_annotation"
        if not bool(getattr(state, "hax_passed", False)):
            return "hax_translation"
        if not bool(getattr(state, "lake_passed", False)):
            return "lean_verification"
        return "completed"

    def _allowed_tools_for_state(self) -> set[str]:
        detected_state = self.detect_pipeline_state()
        if self._pipeline is not None and self._pipeline.current_stage_name() == detected_state:
            return set(self._pipeline.current_step().tools)

        legacy_tools = {
            "build": {"cargo_build", "read_file", "list_files", "report_intent", "write_file", "view"},
            "testing": {
                "cargo_build",
                "cargo_test",
                "read_file",
                "list_files",
                "report_intent",
                "subagent_generate_rust_tests",
                "subagent_write_rust_tests",
                "subagent_write_rust_property_tests",
                "write_file",
                "view",
            },
            "hax_annotation": {
                "cargo_build",
                "read_file",
                "list_files",
                "report_intent",
                "subagent_add_hax_annotations",
                "write_file",
                "view",
            },
            "hax_translation": {
                "cargo_build",
                "cargo_hax_into_lean",
                "read_file",
                "list_files",
                "report_intent",
                "subagent_add_hax_annotations",
                "write_file",
                "view",
            },
            "lean_verification": {
                "cargo_build",
                "cargo_hax_into_lean",
                "lake_build",
                "read_file",
                "list_files",
                "report_intent",
                "write_file",
                "view",
            },
            "completed": {"read_file", "list_files", "report_intent"},
        }
        return legacy_tools.get(detected_state, set())

    def _is_write_allowed_for_stage(self, state_name: str, relative_path: str) -> bool:
        normalized = relative_path.strip().replace("\\", "/").lstrip("./")
        allowed_prefixes = {
            "build": ("src/",),
            "testing": ("src/", "tests/"),
            "hax_annotation": ("src/", "specs/"),
            "hax_translation": ("src/", "specs/"),
            "lean_verification": ("src/", "specs/"),
            "completed": (),
        }
        return any(normalized == prefix.rstrip("/") or normalized.startswith(prefix) for prefix in allowed_prefixes.get(state_name, ()))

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
        if pipeline is not None and pipeline.current_stage_name() == self.detect_pipeline_state():
            return pipeline.allows_write_path(relative_path)
        state_name = self.detect_pipeline_state()
        return self._is_write_allowed_for_stage(state_name, relative_path)

    def _is_write_tool(self, name: str) -> bool:
        return name in {"write_file"}

    def _paths_from_request(self, request: ToolRequest) -> list[str]:
        """Extract relevant file paths from the tool request arguments."""
        paths = []
        
        args = self._parse_tool_args(request)
        path = args.get("path")
        if isinstance(path, str):
            paths.append(path)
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
        state_name = self.detect_pipeline_state()
        tool_name = request.get_tool_name()
        tool_is_allowed = tool_name in self._allowed_tools_for_state()
        result = ToolRequestResult()

        self._logger(
            f"Handling tool permission request stage={state_name} tool={tool_name}"
        )


        if not tool_is_allowed:
            result.kind = ToolRequestResultKind.REJECTED_REQUEST
            result.rules = [
                "Only tools relevant to the current verification pipeline stage are allowed.",
                f"Current stage: {state_name}",
            ]
        
            allowed_tools_for_stage = sorted(self._allowed_tools_for_state())
            allowed_tools_string = f"Allowed tools for stage '{state_name}': {', '.join(allowed_tools_for_stage)}."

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

        tool_paths = self._paths_from_request(request)
        if tool_paths:
            self._logger(
                f"Validating {len(tool_paths)} request path(s) for tool={tool_name}"
            )
        else:
            self._logger(f"No request file paths to validate for tool={tool_name}")

        for tool_path in tool_paths:
            if not self._path_is_in_workspace(relative=tool_path):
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
            elif self._is_write_tool(tool_name) and not self._is_write_allowed(tool_path):
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    f"Writes are restricted by pipeline stage: {state_name}",
                ]
                result.feedback = (
                    f"Denied write to '{tool_path}' during stage '{state_name}'."
                )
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

class ModelManager():
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger
        self._permission_handler = StateAwareToolRequestHandler(logger)
        self._pipeline: Pipeline | None = None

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

    def set_pipeline_state(self, pipeline_state: Any) -> None:
        self._permission_handler.bind_pipeline_state(pipeline_state)

    def create_workspace(self, name: str, input_type: str = "rust_code",overwrite: bool = False) -> Path:
        ws = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._permission_handler.bind_workspace(ws)
        return ws

    def get_current_pipeline_state(self) -> str:
        """Return the currently detected verification pipeline stage."""
        return self._permission_handler.detect_pipeline_state()

    def detect_pipeline_state(self) -> str:
        """Backward-compatible alias for benchmark stage detection."""
        return self.get_current_pipeline_state()

    @property
    def permission_handler(self) -> StateAwareToolRequestHandler:
        return self._permission_handler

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
