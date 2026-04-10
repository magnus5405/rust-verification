"""SDK tool factories and benchmark tool implementations.

This module hosts the canonical benchmark tool implementation so it can be
reused by any model/SDK integration through a shared factory interface.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Awaitable, Callable

from copilot.tools import define_tool

from src.models.model_interface import ToolFactoryInterface
from src.models.pipeline import Pipeline, PipelineStageRecord
from src.models.tooldefs.helpers import (
    SpecialistRunner,
    default_lake_dir,
    ensure_hax_lakefile,
)
from src.models.tooldefs.types import ToolDef


class BenchmarkCopilotToolFactory(ToolFactoryInterface[Any, Pipeline]):
    """Tool factory for Copilot SDK benchmark tools."""

    def create_tools(
        self,
        workspace: Path,
        on_output: Callable[[str], None] | None = None,
    ) -> tuple[list[Any], Pipeline]:
        return create_benchmark_tools(workspace, on_output=on_output, metrics=None)


class ToolRuntime:
    """Workspace-bound runtime dependencies shared by tool implementations."""

    def __init__(
        self,
        workspace: Path,
        specialist_runner: SpecialistRunner | None,
        metrics: Any | None,
        on_output: Callable[[str], None] | None,
    ):
        self.ws = workspace.resolve()
        self.specialist_runner = specialist_runner
        self.metrics = metrics
        self.on_output = on_output


#def _bind_tool(tool_def: Any) -> Callable[..., Awaitable[dict[str, Any]]]:
#    """Create a decorated Copilot tool function from a ToolDef instance."""
#    return define_tool(name=tool_def.name, description=tool_def.description)(tool_def.callable)


def create_benchmark_tools(
    workspace: Path,
    on_output: Callable[[str], None] | None = None,
    specialist_runner: SpecialistRunner | None = None,
    metrics: Any | None = None,
    pipeline_mode: str = "",
) -> tuple[list[ToolDef], Pipeline]:
    """Return benchmark tools bound to *workspace* and the pipeline state."""
    ws = workspace.resolve()

    runtime = ToolRuntime(
        workspace=ws,
        specialist_runner=specialist_runner,
        metrics=metrics,
        on_output=on_output,
    )

    if pipeline_mode == "":
        raise ValueError("Pipeline mode must be specified to create benchmark tools.")
    pipeline: Pipeline = Pipeline.load(pipeline_mode, ws)

    # Imported lazily to avoid circular imports (tooldefs import ToolRuntime).
    from src.models.tooldefs.cargo_build import cargo_build_tool
    from src.models.tooldefs.cargo_hax_into_lean import cargo_hax_into_lean_tool
    from src.models.tooldefs.cargo_test import cargo_test_tool
    from src.models.tooldefs.lake_build import lake_build_tool
    from src.models.tooldefs.list_files import list_files_tool
    from src.models.tooldefs.read_file import read_file_tool
    from src.models.tooldefs.subagent_add_hax_annotations import subagent_add_hax_annotations_tool
    from src.models.tooldefs.subagent_write_rust_tests import (
        subagent_write_rust_tests_tool,
        subagent_generate_rust_tests_tool,
        subagent_write_rust_property_tests_tool
    )
    from src.models.tooldefs.write_file import write_file_tool

    tool_defs = [
        subagent_write_rust_tests_tool(runtime),
        subagent_generate_rust_tests_tool(runtime),
        subagent_write_rust_property_tests_tool(runtime),
        subagent_add_hax_annotations_tool(runtime),
        cargo_build_tool(runtime),
        cargo_test_tool(runtime),
        cargo_hax_into_lean_tool(runtime),
        lake_build_tool(runtime),
        write_file_tool(runtime),
        read_file_tool(runtime),
        list_files_tool(runtime),
    ]






    #tools = [_bind_tool(tool_def) for tool_def in tool_defs]

    return tool_defs, pipeline


# Compatibility aliases used by benchmark helpers.
_default_lake_dir = default_lake_dir
_ensure_hax_lakefile = ensure_hax_lakefile


__all__ = [
    "BenchmarkCopilotToolFactory",
    "Pipeline",
    "PipelineStageRecord",
    "_default_lake_dir",
    "_ensure_hax_lakefile",
    "create_benchmark_tools",
]
