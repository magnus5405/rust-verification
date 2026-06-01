from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

from src.benchmark.aeneas_util import aeneas_init
from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    bump_lean_lsp_invalidation,
    cargo_crate_name,
    run_cmd,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class AeneasInitSubagentParams(BaseModel):
    """Parameters for the aeneas-init subagent."""

    exclusions_path: str = Field(
        default="specs/aeneas_exclusions.txt",
        description="Relative path where the exclusion list will be written",
    )


async def aeneas_init_subagent(
    runtime: ToolRuntime, params: AeneasInitSubagentParams
) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    # Guard: src/ must exist with at least one .rs file
    src_dir = runtime.ws / "src"
    if not src_dir.is_dir():
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(time.monotonic() - start_time_seconds)
        outcome = runtime.record(
            tool_name="aeneas_init_subagent",
            exit_code=-1,
            stdout="",
            stderr="src/ directory is missing. Cannot scan for panic-free functions.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": (
                "BLOCKED: src/ directory is missing. "
                "Write source code to src/ before invoking the aeneas-init subagent."
            ),
        }, outcome)

    rs_files = list(src_dir.rglob("*.rs"))
    if not rs_files:
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(time.monotonic() - start_time_seconds)
        outcome = runtime.record(
            tool_name="aeneas_init_subagent",
            exit_code=-1,
            stdout="",
            stderr="No .rs files found under src/. Cannot scan for panic-free functions.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": (
                "BLOCKED: No .rs files found under src/. "
                "Write source code to src/ before invoking the aeneas-init subagent."
            ),
        }, outcome)

    # -----------------------------------------------------------------------
    # Run aeneas_init from aeneas_util, which handles charon, aeneas,
    # scaffold creation, and cached package population.
    # -----------------------------------------------------------------------
    crate_name = cargo_crate_name(runtime.ws)

    runtime.logger(
        f"Running aeneas_init (crate={crate_name})"
    )
    aeneas_result = await aeneas_init(
        runtime.ws, runtime.on_output if runtime.on_output is not None else (lambda _x: None)
    )

    # Run lake build so the Lean MCP server can pick up the generated files
    runtime.logger(
        f"Running lake build in proofs/ to initialize Lean MCP server (crate={crate_name})"
    )
    lake_result = await run_cmd(
        "lake",
        "build",
        cwd=runtime.ws / "proofs",
        on_output=runtime.on_output,
        timeout=600,
    )
    if lake_result["exit_code"] == 0:
        bump_lean_lsp_invalidation(runtime.ws, runtime.ws / "proofs")
        runtime.logger("lake build succeeded; Lean MCP server invalidation touched.")
    else:
        runtime.logger(
            f"lake build failed with exit code {lake_result['exit_code']}; "
            "Lean MCP server may not be fully initialized."
        )

    elapsed = time.monotonic() - start_time_seconds
    if runtime.metrics is not None:
        runtime.metrics.add_hax_annotation_time(elapsed)

    aeneas_exit_code = aeneas_result.get("exit_code", -1)
    outcome = runtime.record(
        tool_name="aeneas_init_subagent",
        exit_code=aeneas_exit_code,
        stdout=aeneas_result.get("stdout", ""),
        stderr=aeneas_result.get("stderr", ""),
        duration_seconds=elapsed,
    )
    return add_pipeline_notification({
        "exit_code": aeneas_exit_code,
        "status": "ok" if aeneas_exit_code == 0 else "aeneas_failed",
        "subagent": "Aeneas Init",
        "llbc_file": f"{crate_name}.llbc",
        "aeneas_exit_code": aeneas_exit_code,
    }, outcome)


def aeneas_init_subagent_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: AeneasInitSubagentParams) -> dict[str, Any]:
        return await aeneas_init_subagent(runtime, params)

    return ToolDef(
        name="aeneas_init_subagent",
        description=(
            "Run aeneas-init to translate Rust code into Lean via charon/aeneas. "
            "Requires src/ to contain at least one .rs file. "
            "Runs aeneas_init, then lake build in proofs/ to initialize the Lean MCP server."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=AeneasInitSubagentParams,
    )
