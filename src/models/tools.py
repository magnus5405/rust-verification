"""SDK tool factories and benchmark tool implementations.

This module hosts the canonical benchmark tool implementation so it can be
reused by any model/SDK integration through a shared factory interface.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable
import time

from pydantic import BaseModel

from src.benchmark.pipeline import Pipeline, PipelineStageRecord
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.models.path_permissions import is_copilot_tool_output_temp_file, unescape_model_path
from src.models.tooldefs import helpers as tool_helpers
from src.models.tooldefs.helpers import (
    annotate_hax_subagent_content,
    default_lake_dir,
    ensure_hax_lakefile,
    ensure_lake_packages_from_warm_cache,
    ensure_lakefile_artifact_cache_enabled,
    is_generated_lean_path,
    run_cmd,
    rust_tests_bypass_library_coverage,
    safe_resolve,
)

if TYPE_CHECKING:
    from src.benchmark.orchestration.specialist_runner import SpecialistRunner


GLOBAL_ALLOWED_TOOLS: set[str] = {
    "skill",
    "sql",
    "report_intent",
    "view",
    "read_file",
    "glob",
    "rg",
    "list_files",
    "skill",
    "sql",
    "view",
    "list_tasks",
    "get_current_task_description",
    "advance_to_next_task",
    "return_to_previous_task",
    "list_previous_task_summaries",
    "get_task_summary",
    "task_handoff_summary"}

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


def _params_mapping(params: Any) -> dict[str, Any]:
    if isinstance(params, dict):
        return params
    model_dump = getattr(params, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump()
        return dumped if isinstance(dumped, dict) else {}
    dict_method = getattr(params, "dict", None)
    if callable(dict_method):
        dumped = dict_method()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _paths_from_params(params: Any) -> list[str]:
    args = _params_mapping(params)
    paths: list[str] = []
    for key in _PATH_ARGUMENT_KEYS:
        value = args.get(key)
        if isinstance(value, str):
            paths.append(value)
    for key in _PATH_LIST_ARGUMENT_KEYS:
        values = args.get(key)
        if isinstance(values, list):
            paths.extend(value for value in values if isinstance(value, str))
    return paths


def _workspace_relative_path(workspace: Path, rel_or_abs_path: str) -> str | None:
    candidate = Path(unescape_model_path(rel_or_abs_path))
    resolved = (
        candidate.resolve()
        if candidate.is_absolute()
        else (workspace / candidate).resolve()
    )
    try:
        return str(resolved.relative_to(workspace)).replace("\\", "/")
    except ValueError:
        return None


def _current_allowed_tools(pipeline: Pipeline) -> set[str]:
    try:
        return set(pipeline.current_allowed_tools()).union(GLOBAL_ALLOWED_TOOLS)
    except Exception:
        return set(GLOBAL_ALLOWED_TOOLS)


def _stage_name(pipeline: Pipeline) -> str:
    try:
        return pipeline.current_stage_name()
    except Exception:
        return "<unknown>"


def _denied_tool_result(
    runtime: "ToolRuntime",
    *,
    tool_name: str,
    message: str,
    detail: str,
) -> dict[str, Any]:
    start_time_seconds = time.monotonic()
    runtime.logger(
        "Recoverable benchmark tool denial "
        f"stage={_stage_name(runtime.pipeline)} tool={tool_name} detail={detail} "
        f"message={message!r}"
    )
    outcome = runtime.record(
        tool_name=tool_name,
        exit_code=1,
        stdout="",
        stderr=message,
        duration_seconds=time.monotonic() - start_time_seconds,
    )
    result: dict[str, Any] = {
        "exit_code": 1,
        "stdout": "",
        "stderr": message,
        "error": message,
    }
    pipeline = outcome.as_dict()
    if pipeline.get("message"):
        result["pipeline"] = pipeline
    return result

class ToolDef:
    def __init__(
        self,
        name: str,
        description: str,
        runtime: "ToolRuntime",
        callable: Callable[..., Awaitable[dict[str, Any]]],
        paramtypes: type[BaseModel],
    ) -> None:
        self.name = name
        self.description = description
        self.runtime = runtime
        self.callable = callable
        # Pydantic BaseModel type for the tool's parameters.
        self.paramtypes = paramtypes


def _noop_logger(_message: str) -> None:
    """Default logger used by tests and lightweight helper call sites."""
    return None


class ToolRuntime:
    """Workspace-bound runtime dependencies shared by tool implementations."""

    def __init__(
        self,
        workspace: Path,
        specialist_runner: Callable[[str, str], Awaitable[Any]] | None = None,
        metrics: Any | None = None,
        logger: Callable[[str], None] | None = None,
        on_output: Callable[[str], None] | None = None,
        pipeline: Pipeline | None = None,
    ) -> None:
        if pipeline is None:
            raise ValueError("ToolRuntime requires a pipeline.")
        self.ws = workspace.resolve()
        self.specialist_runner = specialist_runner
        self.metrics = metrics
        self.logger = logger if logger is not None else _noop_logger
        self.on_output = on_output
        self.pipeline = pipeline
        self.record = self.pipeline.record


def _guard_tool_callable(tool_def: ToolDef, runtime: ToolRuntime) -> ToolDef:
    original = tool_def.callable
    tool_name = tool_def.name

    async def guarded(params: Any) -> dict[str, Any]:
        stage_name = _stage_name(runtime.pipeline)
        allowed_tools = _current_allowed_tools(runtime.pipeline)
        if tool_name not in allowed_tools:
            allowed = ", ".join(sorted(allowed_tools))
            return _denied_tool_result(
                runtime,
                tool_name=tool_name,
                detail="tool_not_allowed_for_stage",
                message=(
                    f"Tool '{tool_name}' is not allowed during stage '{stage_name}'. "
                    f"Allowed tools for this stage: {allowed}."
                ),
            )

        for raw_path in _paths_from_params(params):
            relative_path = _workspace_relative_path(runtime.ws, raw_path)
            if relative_path is None:
                if tool_name == "read_file" and is_copilot_tool_output_temp_file(raw_path):
                    continue
                return _denied_tool_result(
                    runtime,
                    tool_name=tool_name,
                    detail=f"path_outside_workspace path={raw_path!r}",
                    message=(
                        f"Tool '{tool_name}' cannot access '{raw_path}' because it is "
                        "outside the active benchmark workspace."
                    ),
                )
            if tool_name in _WRITE_TOOL_NAMES and not runtime.pipeline.allows_write_path(
                relative_path
            ):
                allowed_targets = ", ".join(runtime.pipeline.write_targets()) or "<none>"
                return _denied_tool_result(
                    runtime,
                    tool_name=tool_name,
                    detail=f"write_path_not_allowed path={raw_path!r}",
                    message=(
                        f"Tool '{tool_name}' cannot write '{raw_path}' during stage "
                        f"'{stage_name}'. Allowed write targets for this stage: "
                        f"{allowed_targets}."
                    ),
                )

        return await original(params)

    tool_def.callable = guarded
    return tool_def


def initialize_tool_defs() -> list[Callable[[ToolRuntime], ToolDef]]:
    from src.models.tooldefs.cargo_build import cargo_build_tool
    from src.models.tooldefs.cargo_hax_into_lean import cargo_hax_into_lean_tool
    from src.models.tooldefs.cargo_test import cargo_test_tool
    from src.models.tooldefs.lake_build import lake_build_tool
    from src.models.tooldefs.list_files import list_files_tool
    from src.models.tooldefs.read_file import read_file_tool
    from src.models.tooldefs.subagent_add_hax_annotations import subagent_add_hax_annotations_tool
    from src.models.tooldefs.get_current_task_description import get_current_task_description_tool
    from src.models.tooldefs.advance_to_next_task import advance_to_next_task_tool
    from src.models.tooldefs.list_tasks import list_tasks_tool
    from src.models.tooldefs.return_to_previous_task import return_to_previous_task_tool
    from src.models.tooldefs.subagent_write_rust_tests import (
        subagent_generate_rust_tests,
        subagent_write_rust_property_tests_tool,
        subagent_write_rust_tests_tool,
    )
    from src.models.tooldefs.task_handoff_summary import (
        get_task_summary_tool,
        list_previous_task_summaries_tool,
        task_handoff_summary_tool,
    )
    from src.models.tooldefs.write_file import write_file_tool

    tool_defs: list[Callable[[ToolRuntime], ToolDef]] = [
        subagent_generate_rust_tests,
        subagent_write_rust_tests_tool,
        subagent_write_rust_property_tests_tool,
        subagent_add_hax_annotations_tool,
        cargo_hax_into_lean_tool,
        cargo_build_tool,
        cargo_test_tool,
        lake_build_tool,
        write_file_tool,
        read_file_tool,
        list_files_tool,
        get_current_task_description_tool,
        list_tasks_tool,
        advance_to_next_task_tool,
        return_to_previous_task_tool,
        list_previous_task_summaries_tool,
        task_handoff_summary_tool,
        get_task_summary_tool,
    ]
    return tool_defs


def create_benchmark_tools(
    workspace: Path,
    pipeline_mode: str,
    tool_names: set[str],
    specialist_runner: SpecialistRunner,
    logger: Callable[[str], None] | None = None,
    on_output: Callable[[str], None] | None = None,
    metrics: Any | None = None,
    pipeline_state: Pipeline | None = None,
    turn_type: BenchmarkTurnType = BenchmarkTurnType.CONTINUOUS,
) -> tuple[list[ToolDef], Pipeline]:
    """Return benchmark tools bound to *workspace* and the pipeline state."""
    ws = workspace.resolve()
    pipeline = pipeline_state or Pipeline.load(pipeline_mode, ws, turn_type=turn_type)

    runtime = ToolRuntime(
        workspace=ws,
        specialist_runner=specialist_runner,
        metrics=metrics,
        on_output=on_output,
        logger=logger or _noop_logger,
        pipeline=pipeline,
    )

    unbound_tool_defs = initialize_tool_defs()

    # Bind the runtime to the defined tools and guard stage/path invariants.
    tool_defs = [
        _guard_tool_callable(unbound_tool_def(runtime), runtime)
        for unbound_tool_def in unbound_tool_defs
    ]
    
    tool_defs = [tool_def for tool_def in tool_defs if tool_def.name in tool_names]

    return tool_defs, pipeline


# Compatibility aliases used by benchmark helpers.
PipelineState = Pipeline
_default_lake_dir = default_lake_dir
_ensure_hax_lakefile = ensure_hax_lakefile
LEAN_HAX_WARMUP_ROOT: Path = tool_helpers.LEAN_HAX_WARMUP_ROOT
LEAN_HAX_WARMUP_PACKAGES: Path = tool_helpers.LEAN_HAX_WARMUP_PACKAGES
_ensure_lakefile_artifact_cache_enabled = ensure_lakefile_artifact_cache_enabled
_annotate_hax_subagent_content = annotate_hax_subagent_content
_is_generated_lean_path = is_generated_lean_path
_run_cmd = run_cmd
_rust_tests_bypass_library_coverage = rust_tests_bypass_library_coverage
_safe_resolve = safe_resolve


def _ensure_lake_packages_from_warm_cache(lean_dir: Path, package_name: str) -> dict[str, Any]:
    tool_helpers.LEAN_HAX_WARMUP_ROOT = LEAN_HAX_WARMUP_ROOT
    tool_helpers.LEAN_HAX_WARMUP_PACKAGES = LEAN_HAX_WARMUP_PACKAGES
    return ensure_lake_packages_from_warm_cache(lean_dir, package_name)


__all__ = [
    "Pipeline",
    "PipelineState",
    "PipelineStageRecord",
    "_annotate_hax_subagent_content",
    "_default_lake_dir",
    "_ensure_hax_lakefile",
    "_ensure_lake_packages_from_warm_cache",
    "_ensure_lakefile_artifact_cache_enabled",
    "_is_generated_lean_path",
    "_run_cmd",
    "_rust_tests_bypass_library_coverage",
    "_safe_resolve",
    "create_benchmark_tools",
]
