from src.models.tools import GLOBAL_ALLOWED_TOOLS
import json
from pathlib import Path
from typing import Any, Callable


from src.models.model_interface import (
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.benchmark.pipeline import Pipeline
from src.models.path_permissions import is_copilot_tool_output_temp_file, unescape_model_path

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

_READ_TOOLS_ALLOW_COPILOT_TEMP: frozenset[str] = frozenset(
    {"view", "read_file", "glob", "rg"}
)


class StateAwareToolRequestHandler(ToolRequestHandler):
    def __init__(
        self, logger: Callable[[str], None], pipeline: Pipeline, workspace_root: Path
    ) -> None:
        self._logger = logger
        self._pipeline: Pipeline = pipeline
        self._workspace_root: Path = workspace_root

    def _path_is_in_workspace(self, relative: str) -> bool:
        """Check whether a path is inside the workspace"""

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
        """Return the workspace root."""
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
        candidate = Path(unescape_model_path(rel_or_abs_path))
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

        all_allowed_tools: set[str] = self._allowed_tools_for_state().union(GLOBAL_ALLOWED_TOOLS)
        tool_is_allowed: bool = tool_name in all_allowed_tools

        result = ToolRequestResult()

        self._logger(f"Handling tool permission request stage={state_name} tool={tool_name}")

        tool_paths = request.get_arguments().paths

        if tool_paths:
            self._logger(f"Validating {len(tool_paths)} request path(s) for tool={tool_name}")
        else:
            self._logger(f"No request file paths to validate for tool={tool_name}")

        for tool_path in tool_paths:
            normalized_tool_path = unescape_model_path(tool_path)
            workspace_relative_path = self._workspace_relative_path(normalized_tool_path)
            if workspace_relative_path is None:
                if tool_name in _READ_TOOLS_ALLOW_COPILOT_TEMP and is_copilot_tool_output_temp_file(
                    normalized_tool_path
                ):
                    self._logger(
                        "Tool permission decision "
                        f"stage={state_name} tool={tool_name} "
                        f"detail=copilot_temp_tool_output_allowed path={tool_path!r}"
                    )
                    continue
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

        if not tool_is_allowed:
            result.kind = ToolRequestResultKind.ALLOWED_REQUEST
            result.rules = [
                "Stage-mismatched benchmark tools are handled as recoverable tool results.",
                f"Current stage: {state_name}",
            ]
            allowed_tools_string = (
                f"Allowed tools for stage '{state_name}': {', '.join(sorted(all_allowed_tools))}."
            )

            result.feedback = (
                f"Tool '{tool_name}' is not relevant to stage '{state_name}'. "
                "The benchmark tool guard will return this as normal tool feedback instead "
                f"of ending the session. {allowed_tools_string}"
            )
            result.message = f"Tool '{tool_name}' is not relevant to stage '{state_name}'."
            result.path = "/"
            self._log_request_result(
                state_name=state_name,
                tool_name=tool_name,
                result=result,
                detail="recoverable_tool_not_allowed_for_stage",
            )
            return result

        for tool_path in tool_paths:
            normalized_tool_path = unescape_model_path(tool_path)
            workspace_relative_path = self._workspace_relative_path(normalized_tool_path)
            if workspace_relative_path is not None and self._is_write_tool(
                tool_name
            ) and not self._is_write_allowed(
                workspace_relative_path
            ):
                result.kind = ToolRequestResultKind.ALLOWED_REQUEST
                result.rules = [
                    f"Writes are restricted by pipeline stage: {state_name}",
                    "Stage write-target mismatches are handled as recoverable tool results.",
                ]
                result.feedback = f"Denied write to '{tool_path}' during stage '{state_name}'."
                result.message = "Requested write target is not allowed in the current stage."
                result.path = "/"
                self._log_request_result(
                    state_name=state_name,
                    tool_name=tool_name,
                    result=result,
                    detail=f"recoverable_write_path_not_allowed path={tool_path!r}",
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
