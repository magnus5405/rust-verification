from pydantic import BaseModel
from pathlib import Path
from shutil import which

from src.models.tooldefs.helpers import (
    AENEAS_TOOLCHAIN_DIR,
    create_file_structure_aeneas,
    format_result,
    run_cmd,
    cargo_crate_name,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class AeneasToolchainParams(BaseModel):
    """Parameters for the Aeneas toolchain - no user input needed."""


def _tool_binary(name: str) -> str:
    """Resolve Aeneas toolchain binaries even when they are not on PATH."""
    path = which(name)
    if path is not None:
        return path

    bundled = {
        "charon": Path(AENEAS_TOOLCHAIN_DIR) / "charon" / "bin" / "charon",
        "aeneas": Path(AENEAS_TOOLCHAIN_DIR) / "bin" / "aeneas",
    }.get(name)
    if bundled is not None and bundled.exists():
        return str(bundled)
    return name


async def action(runtime: ToolRuntime, params: AeneasToolchainParams) -> dict:
    crate_name = cargo_crate_name(runtime.ws)

    charon_raw = await run_cmd(
        _tool_binary("charon"),
        "cargo",
        "--preset=aeneas",
        "--dest-file={}".format(runtime.ws / f"{crate_name}.llbc"),
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
    )
    hd = float(charon_raw.get("duration_seconds", 0.0))

    if charon_raw["exit_code"] != 0:
        runtime.record(
            "aeneas_toolchain",
            charon_raw["exit_code"],
            charon_raw["stdout"],
            charon_raw["stderr"],
            duration_seconds=hd,
        )
        return format_result(charon_raw)

    # aeneas -backend lean my_crate.llbc -dest proofs -subdir /MyCrate/Code -split-files -namespace MyCrate
    aeneas_raw = await run_cmd(
        _tool_binary("aeneas"),
        "-backend",
        "lean",
        f"{crate_name}.llbc",
        "-dest",
        "proofs",
        "-subdir",
        f"/{crate_name}/Code",
        "-split-files",
        "-namespace",
        crate_name,
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
    )

    # if /{crate_name}/Code/TypesExtpernal_template.lean is generated, move it to TypesExternal.lean
    if (runtime.ws / "proofs" / crate_name / "Code" / "TypesExternal_Template.lean").exists():
        (runtime.ws / "proofs" / crate_name / "Code" / "TypesExternal_Template.lean").rename(
            runtime.ws / "proofs" / crate_name / "Code" / "TypesExternal.lean"
        )

    if (runtime.ws / "proofs" / crate_name / "Code" / "FunsExternal_Template.lean").exists():
        (runtime.ws / "proofs" / crate_name / "Code" / "FunsExternal_Template.lean").rename(
            runtime.ws / "proofs" / crate_name / "Code" / "FunsExternal.lean"
        )

    # call the helper function to generate the Lean files
    create_file_structure_aeneas(workspace=runtime.ws, crate_name=crate_name)

    runtime.record(
        "aeneas_toolchain",
        aeneas_raw["exit_code"],
        aeneas_raw["stdout"],
        aeneas_raw["stderr"],
        duration_seconds=hd,
    )
    return format_result(aeneas_raw)


def aeneas_toolchain_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: AeneasToolchainParams) -> dict:
        return await action(runtime, params)

    return ToolDef(
        name="aeneas_toolchain",
        description=(
            "Run the Aeneas toolchain on the Rust crate in the workspace, generating Lean proofs and an llbc file."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=AeneasToolchainParams,
    )
