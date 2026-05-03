from typing import Any

from pydantic import BaseModel

from src.models.tooldefs.helpers import format_result, lean_package_name, run_cmd
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class LeanCodeGenerationParams(BaseModel):
    """Parameters for lean code generation tool."""


# Does not work as anaeas is not in path, welp
async def action(runtime: ToolRuntime, params: LeanCodeGenerationParams) -> dict[str, Any]:
    crate_name = lean_package_name(runtime.ws)
    namespace = "".join(part.capitalize() for part in crate_name.split("_") if part)
    raw = await run_cmd(
        "aeneas",
        "-backend",
        "lean",
        f"{crate_name}.llbc",
        "-dest",
        "proofs",
        "-subdir",
        f"/{namespace}/Code",
        "-split-files",
        "-namespace",
        namespace,
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
    )
    hd = float(raw.get("duration_seconds", 0.0))

    # if runtime.metrics is not None:
    # no lean-codegen-specific metric,

    runtime.record(
        "lean_code_generation",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=hd,
    )
    return format_result(raw)


def lean_code_generation_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: LeanCodeGenerationParams) -> dict[str, Any]:
        return await action(runtime, params)

    return ToolDef(
        name="lean_code_generation",
        description=(
            "Run `aeneas -backend lean <crate_name>.llbc -dest proofs "
            "-subdir /<Namespace>/Code -split-files -namespace <Namespace>` "
            "to generate Lean code from the crate's LLBC file. "
            "PREREQUISITES: the crate root must already contain a valid "
            "`.llbc` file, typically produced by `charon cargo --preset=aeneas`. "
            "This writes Lean files under `proofs/<Namespace>/Code/`, including "
            "`Types.lean` for Rust types, `Funs.lean` for translated Rust functions, "
            "`FunsExternal_Template.lean` for external function stubs you complete, "
            "and `TypesExternal_Template.lean` for external type stubs you complete. "
            "Key flags: `-split-files` writes separate files per declaration group, "
            "`-dest <dir>` sets the output directory, `-subdir <dir>` sets the "
            "subdirectory within that output, and `-namespace <name>` sets the "
            "Lean namespace prefix."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=LeanCodeGenerationParams,
    )
