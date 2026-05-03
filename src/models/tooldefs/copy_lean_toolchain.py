from typing import Any

from pydantic import BaseModel

from src.models.tooldefs.helpers import format_result, run_cmd
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class CopyLeanToolchainParams(BaseModel):
    """Parameters for copy lean toolchain tool - no user input needed."""


async def action(runtime: ToolRuntime, params: CopyLeanToolchainParams) -> dict[str, Any]:
    raw = await run_cmd(
        "cp",
        "/path/to/aeneas/backends/lean/lean-toolchain",
        "proofs/lean-toolchain",
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
    )
    hd = float(raw.get("duration_seconds", 0.0))

    # if runtime.metrics is not None:
    # do we need a metric for this?

    runtime.record(
        "copy_lean_toolchain",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=hd,
    )
    return format_result(raw)


def copy_lean_toolchain_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: CopyLeanToolchainParams) -> dict[str, Any]:
        return await action(runtime, params)

    return ToolDef(
        name="copy_lean_toolchain",
        description=(
            "Run `cp /path/to/aeneas/backends/lean/lean-toolchain "
            "proofs/lean-toolchain` to copy the Aeneas Lean toolchain file "
            "into the generated proofs directory."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=CopyLeanToolchainParams,
    )
