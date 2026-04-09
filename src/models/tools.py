"""SDK tool factories and benchmark tool implementations.

This module hosts the canonical benchmark tool implementation so it can be
reused by any model/SDK integration through a shared factory interface.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shlex
import time
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any, Awaitable, Callable, Dict

from copilot.tools import define_tool
from pydantic import BaseModel, Field

from src.models.pipeline import Pipeline, PipelineStageRecord
from src.models.model_interface import ToolFactoryInterface
from src.models.instructions.skills import get_subagent_skill_instruction
from src.models.tools.helpers import SpecialistRunner

# ---------------------------------------------------------------------------
# Pydantic parameter models
# ---------------------------------------------------------------------------

class BenchmarkCopilotToolFactory(ToolFactoryInterface[Any, Pipeline]):
    """Tool factory for Copilot SDK benchmark tools."""

    def create_tools(
        self,
        workspace: Path,
        on_output: Callable[[str], None] | None = None,
    ) -> tuple[list[Any], Pipeline]:
        return create_benchmark_tools(workspace, on_output=on_output, metrics=None)

class ToolRuntime():
    def __init__(self,
                 workspace: Path,
                 specialist_runner: SpecialistRunner | None,
                 metrics: Any | None,
                 on_output: Callable[[str], None] | None):
        self.ws = workspace.resolve()
        self.specialist_runner = specialist_runner
        self.metrics = metrics
        self.on_output = on_output

def create_benchmark_tools(
    workspace: Path,
    on_output: Callable[[str], None] | None = None,
    specialist_runner: SpecialistRunner | None = None,
    metrics: Any | None = None,
    pipeline_mode: str = "",
) -> tuple[list[Callable[..., Awaitable[dict[str, Any]]]], Pipeline]:
    """Return benchmark tools bound to *workspace* and the pipeline state."""
    ws = workspace.resolve()

    runtime = ToolRuntime(workspace=ws, specialist_runner=specialist_runner, metrics=metrics)

    if pipeline_mode == "":
        raise ValueError("Pipeline mode must be specified to create benchmark tools.")
    pipeline: Pipeline = Pipeline.load(pipeline_mode, ws)


    @define_tool(
        name="subagent_write_rust_property_tests",
        description=(
            "Run the specialist property-test subagent. "
            "It reads src/lib.rs, writes property-based tests to tests/test_prop.rs, "
            "and marks the tests prerequisite as complete for pipeline progression. "
            "Call this before cargo_test.\n\n"
            + get_subagent_skill_instruction("subagent_write_rust_property_tests")
        ),
    )


    @define_tool(
        name="subagent_generate_rust_tests",
        description=(
            "Run unit-test and property-test specialist subagents in parallel. "
            "It generates tests/test_unit.rs and tests/test_prop.rs concurrently."
        ),
    )
    

    @define_tool(
        name="subagent_add_hax_annotations",
        description=(
            "Run the specialist hax-annotation subagent. "
            "It annotates src/lib.rs with hax_lib contracts and writes notes to specs/hax_annotations.txt. "
            "Call this before cargo_hax_into_lean.\n\n"
            + get_subagent_skill_instruction("subagent_add_hax_annotations")
        ),
    )
    

    @define_tool(
        name="cargo_build",
        description=(
            "Run the `cargo_build` custom tool on the Rust project in the benchmark workspace. "
            "Returns exit_code and stdout on success. On failure returns "
            "exit_code, stdout, and stderr. "
            "PREREQUISITE: src/lib.rs must exist and contain code. "
            "This must succeed (exit_code 0) before cargo_test can be run."
        ),
    )
    

    @define_tool(
        name="cargo_test",
        description=(
            "Run `cargo test` on the Rust project in the benchmark workspace. "
            "PREREQUISITE: cargo_build must have succeeded (exit_code 0) first. "
            "Returns exit_code and stdout on success. On failure returns "
            "exit_code, stdout, and stderr."
        ),
    )


    @define_tool(
        name="cargo_hax_into_lean",
        description=(
            "Run `cargo hax into lean` to translate Rust code (with hax macros) "
            "into Lean 4 proof files. Output lands in the proofs/ directory. "
            "PREREQUISITES: cargo_build must succeed for the current code, and "
            "cargo_test plus hax annotations must each have been completed at least once. "
            "You should add hax annotations and rebuild before calling this."
        ),
    )
    

    @define_tool(
        name="lake_build",
        description=(
            "Run `lake build` in the Lean project directory to verify proofs. "
            "PREREQUISITE: cargo_hax_into_lean must have succeeded (exit_code 0) "
            "first. On failure returns exit_code, stdout, and stderr with Lean "
            "type-checking or proof errors."
        ),
    )
    

    @define_tool(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_unit.rs', 'tests/test_prop.rs', etc. "
            "Writing to src/ resets the build - you must re-run cargo_build. "
            "Writing to tests/ resets test status - you must re-run cargo_test."
        ),
    )
    

    @define_tool(
        name="read_file",
        description=(
            "Read the contents of a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs'. Returns the full file text."
        ),
    )
    

    @define_tool(
        name="list_files",
        description=(
            "List files and directories in the benchmark workspace. "
            "Use relative paths like '.' or 'src'. "
            "Returns a list of names (directories end with /)."
        ),
    )

    

    return (
        [
            subagent_generate_rust_tests,
            subagent_write_rust_tests,
            subagent_write_rust_property_tests,
            subagent_add_hax_annotations,
            cargo_build,
            cargo_test,
            cargo_hax_into_lean,
            lake_build,
            write_file,
            read_file,
            list_files,
        ],
        pipeline,
    )


__all__ = [
    "BenchmarkCopilotToolFactory",
    "Pipeline",
    "PipelineStageRecord",
    "_default_lake_dir",
    "_ensure_hax_lakefile",
    "create_benchmark_tools",
]
