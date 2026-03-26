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

class StateAwareToolRequestHandler(ToolRequestHandler):
    def __init__(self, logger: Callable[[str], None]) -> None:
        self._logger = logger
        self._pipeline_state: Any | None = None

    def bind_pipeline_state(self, pipeline_state: Any | None) -> None:
        """Bind the current benchmark pipeline state to permission decisions."""
        self._pipeline_state = pipeline_state

    def detect_pipeline_state(self) -> str:
        """Detect the current benchmark pipeline stage from pipeline flags."""
        state = self._pipeline_state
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
        base_tools = {"read_file", "list_files", "write_file", "report_intent"}
        by_stage = {
            "build": {"cargo_build"},
            "testing": {"cargo_build", "subagent_write_rust_tests", "cargo_test"},
            "hax_annotation": {"cargo_build", "subagent_add_hax_annotations"},
            "hax_translation": {"cargo_build", "subagent_add_hax_annotations", "cargo_hax_into_lean"},
            "lean_verification": {"cargo_build", "cargo_hax_into_lean", "lake_build"},
            "completed": {"lake_build"},
        }
        return base_tools | by_stage.get(state_name, set())

    def handle_request(self, request: ToolRequest, logger: Any) -> ToolRequestResult:
        state_name = self.detect_pipeline_state()
        allowed = self._allowed_tools_for_state(state_name)
        tool_name = request.get_tool_name()
        result = ToolRequestResult()
        if tool_name in allowed:
            result.kind = ToolRequestResultKind.ALLOWED_REQUEST
            result.rules = [f"Allowed for current pipeline stage: {state_name}"]
            result.feedback = f"Approved '{tool_name}' for stage '{state_name}'."
            result.message = ""
        else:
            result.kind = ToolRequestResultKind.REJECTED_REQUEST
            result.rules = [
                "Only tools relevant to the current verification pipeline stage are allowed.",
                f"Current stage: {state_name}",
            ]
            result.feedback = (
                f"Denied '{tool_name}'. Use tools relevant to stage '{state_name}'.\nAllowed tools for the current stage:{allowed}"
            )
            result.message = f"Tool '{tool_name}' is not relevant to stage '{state_name}'."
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
        self.set_pipeline_state(None)
        return ws

    def getActiveWorkspace(self):
        return self._active_workspace if hasattr(self, "_active_workspace") else None

    def set_pipeline_state(self, pipeline_state: Any | None) -> None:
        """Update the permission handler with the current pipeline state object."""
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
