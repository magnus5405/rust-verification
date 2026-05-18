"""hax-toolchain: run cargo-hax-into-lean, cargo build, and lake build in sequence.

Aborts immediately if any step returns a non-zero exit code.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.models.tooldefs.cargo_build import action as cargo_build_action
from src.models.tooldefs.cargo_build import CargoBuildParams
from src.models.tooldefs.cargo_hax_into_lean import cargo_hax_into_lean
from src.models.tooldefs.cargo_hax_into_lean import CargoHaxIntoLeanParams
from src.models.tooldefs.lake_build import lake_build
from src.models.tooldefs.lake_build import LakeBuildParams
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class HaxToolchainParams(BaseModel):
    """Parameters for hax-toolchain - no user input needed."""


async def hax_toolchain(
    runtime: ToolRuntime,
    params: HaxToolchainParams,
) -> dict[str, Any]:
    """Run the full hax verification toolchain: hax-into-lean → cargo-build → lake-build."""

    # Step 1: cargo hax into lean
    hax_result = await cargo_hax_into_lean(runtime, CargoHaxIntoLeanParams())
    if hax_result.get("exit_code") != 0:
        return {
            **hax_result,
            "step_failed": "cargo_hax_into_lean",
        }

    # Step 2: cargo build
    build_result = await cargo_build_action(runtime, CargoBuildParams())
    if build_result.get("exit_code") != 0:
        return {
            **build_result,
            "step_failed": "cargo_build",
        }

    # Step 3: lake build
    lake_result = await lake_build(runtime, LakeBuildParams())
    if lake_result.get("exit_code") != 0:
        return {
            **lake_result,
            "step_failed": "lake_build",
        }

    return {
        "exit_code": 0,
        "stdout": "hax-toolchain completed successfully: cargo-hax-into-lean, cargo-build, and lake-build all passed.",
        "hax_result": hax_result,
        "build_result": build_result,
        "lake_result": lake_result,
    }


def hax_toolchain_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: HaxToolchainParams) -> dict[str, Any]:
        return await hax_toolchain(runtime, params)

    return ToolDef(
        name="hax-toolchain",
        description=(
            "Run the full hax verification toolchain in sequence: "
            "`cargo hax into lean` → `cargo build` → `lake build`. "
            "Aborts immediately if any step fails (non-zero exit code). "
            "PREREQUISITES: src/lib.rs must exist with hax-annotated Rust code. "
            "Use this as a single command to translate, compile, and verify proofs."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=HaxToolchainParams,
    )
