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
        self._pipeline: Pipeline | None = None
        self._legacy_pipeline_state: Any | None = None
        self._workspace_root: Path | None = None

    def bind_pipeline(self, pipeline: Pipeline | None) -> None:
        """Bind the current pipeline manager used for permission decisions."""
        self._pipeline = pipeline
        self._legacy_pipeline_state = None

    def bind_pipeline_state(self, pipeline_state: Any | None) -> None:
        """Backward-compatible alias for binding a pipeline object or legacy state."""
        if isinstance(pipeline_state, Pipeline):
            self.bind_pipeline(pipeline_state)
            return
        self._pipeline = None
        self._legacy_pipeline_state = pipeline_state

    def bind_workspace(self, workspace: Path | None) -> None:
        """Bind the current benchmark workspace root to permission decisions."""
        self._workspace_root = workspace.resolve() if workspace is not None else None

    def _current_workspace_root(self) -> Path | None:
        """Return the workspace root from the pipeline or legacy binding."""
        if self._pipeline is not None:
            return self._pipeline.workspace_root
        return self._workspace_root

    def detect_pipeline_state(self) -> str:
        """Detect the current benchmark pipeline stage from the bound pipeline."""
        pipeline = self._pipeline
        if pipeline is not None:
            return pipeline.current_stage_name()

        state = self._legacy_pipeline_state
        if state is None:
            return "build"

        build_passed = bool(getattr(state, "build_passed", False))
        tests_passed_once = bool(getattr(state, "tests_passed_once", False))
        hax_annotations_present_once = bool(
            getattr(state, "hax_annotations_present_once", False)
        )
        hax_passed = bool(getattr(state, "hax_passed", False))
        lake_passed = bool(getattr(state, "lake_passed", False))

        if lake_passed:
            return "completed"
        if hax_passed:
            return "lean_verification"
        if tests_passed_once and hax_annotations_present_once:
            return "hax_translation"
        if tests_passed_once and not hax_annotations_present_once:
            return "hax_annotation"
        if build_passed:
            return "testing"
        return "build"

    def _allowed_tools_for_state(self, state_name: str) -> set[str]:
        pipeline = self._pipeline
        if pipeline is not None:
            return set(pipeline.current_step().tools)

        base_tools = {"read_file", "list_files", "write_file", "report_intent"}
        by_stage = {
            "build": {"cargo_build"},
            "testing": {"cargo_build", "subagent_write_rust_tests", "cargo_test"},
            "hax_annotation": {"cargo_build"},
            "hax_translation": {"cargo_build", "cargo_hax_into_lean"},
            "lean_verification": {"cargo_build", "cargo_hax_into_lean", "lake_build"},
            "completed": {"lake_build"},
        }
        return base_tools | by_stage.get(state_name, set())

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

    def _paths_from_request(self, tool_name: str, args: dict[str, Any]) -> tuple[str, ...]:
        key_by_tool = {
            "read_file": ("path",),
            "write_file": ("path",),
            "list_files": ("path",),
            "subagent_write_rust_tests": ("tests_path",),
            "subagent_write_rust_property_tests": ("tests_path",),
            "subagent_generate_rust_tests": ("unit_tests_path", "prop_tests_path"),
            "subagent_add_hax_annotations": ("spec_path", "src/lib.rs"),
        }
        keys = key_by_tool.get(tool_name, ())
        paths: list[str] = []
        for key in keys:
            value = args.get(key)
            if isinstance(value, str):
                paths.append(value)
        return tuple(paths)

    def _allowed_write_prefixes_for_state(self, state_name: str) -> tuple[str, ...]:
        pipeline = self._pipeline
        if pipeline is not None:
            return pipeline.write_targets()

        by_stage: dict[str, tuple[str, ...]] = {
            "build": (),
            "testing": ("tests/",),
            "hax_annotation": ("src/lib.rs",),
            "hax_translation": ("src/lib.rs",),
            "lean_verification": ("src/lib.rs",),
            "completed": (),
        }
        return by_stage.get(state_name, ())

    def _is_write_allowed_for_stage(self, state_name: str, path_in_workspace: str) -> bool:
        normalized = path_in_workspace.strip().lstrip("./").replace("\\", "/")
        allowed_prefixes = self._allowed_write_prefixes_for_state(state_name)
        return any(
            normalized == prefix or normalized.startswith(prefix)
            for prefix in allowed_prefixes
        )

    def _is_write_allowed(self, path_in_workspace: str) -> bool:
        pipeline = self._pipeline
        if pipeline is not None:
            return pipeline.allows_write_path(path_in_workspace)
        state_name = self.detect_pipeline_state()
        return self._is_write_allowed_for_stage(state_name, path_in_workspace)

    def handle_request(self, request: ToolRequest, logger: Any) -> ToolRequestResult:
        state_name = self.detect_pipeline_state()
        allowed = self._allowed_tools_for_state(state_name)
        tool_name = request.get_tool_name()
        args = self._parse_tool_args(request)
        result = ToolRequestResult()

        if tool_name not in allowed:
            result.kind = ToolRequestResultKind.REJECTED_REQUEST
            result.rules = [
                "Only tools relevant to the current verification pipeline stage are allowed.",
                f"Current stage: {state_name}",
            ]
            result.feedback = f"Denied '{tool_name}'. Use tools relevant to stage '{state_name}'."
            result.message = f"Tool '{tool_name}' is not relevant to stage '{state_name}'."
            result.path = "/"
            logger(
                f"Tool permission decision stage={state_name} tool={tool_name} kind={result.kind.value}"
            )
            return result

        tool_paths = self._paths_from_request(tool_name, args)
        workspace_root = self._current_workspace_root()
        for tool_path in tool_paths:
            resolved = self._resolve_workspace_path(tool_path)
            if resolved is None:
                result.kind = ToolRequestResultKind.REJECTED_REQUEST
                result.rules = [
                    "Read/write access is limited to files inside the active benchmark workspace.",
                ]
                result.feedback = f"Denied '{tool_name}' path outside workspace: {tool_path}"
                result.message = "File access outside the benchmark workspace is not allowed."
                result.path = "/"
                return result

            if tool_name in {
                "write_file",
                "subagent_write_rust_tests",
                "subagent_write_rust_property_tests",
                "subagent_generate_rust_tests",
                "subagent_add_hax_annotations",
            }:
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

        if tool_name in allowed:
            result.kind = ToolRequestResultKind.ALLOWED_REQUEST
            result.rules = [f"Allowed for current pipeline stage: {state_name}"]
            result.feedback = f"Approved '{tool_name}' for stage '{state_name}'."
            result.message = ""
        result.path = "/"
        logger(
            f"Tool permission decision stage={state_name} tool={tool_name} kind={result.kind.value}"
        )
        return result

class ModelManager():
    def __init__(self, logger: Callable[[str], None]):
        self._logger = logger

        self.permission_handler = StateAwareToolRequestHandler(logger)
        self._permission_handler = self.permission_handler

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

    def createWorkspace(self, name: str, input_type: str, overwrite: bool):
        #self._modelManager._active_workspace = ws
        ws: Path = self._workspace_mgr.create(name, input_type=input_type, overwrite=overwrite)
        self._active_workspace = ws
        self.permission_handler.bind_workspace(ws)
        self.set_pipeline_state(None)
        return ws

    def getActiveWorkspace(self):
        return self._active_workspace if hasattr(self, "_active_workspace") else None

    def set_pipeline(self, pipeline: Pipeline | None) -> None:
        """Update the permission handler with the current pipeline object."""
        self.permission_handler.bind_pipeline(pipeline)

    def set_pipeline_state(self, pipeline_state: Any | None) -> None:
        """Backward-compatible alias for binding a pipeline object or legacy state."""
        self.permission_handler.bind_pipeline_state(pipeline_state)

    def detect_pipeline_state(self) -> str:
        """Return the currently detected verification pipeline stage."""
        return self.permission_handler.detect_pipeline_state()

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
