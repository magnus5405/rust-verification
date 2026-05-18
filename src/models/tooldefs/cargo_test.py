from __future__ import annotations

from typing import Any

from pydantic import BaseModel


from src.models.tools import ToolDef
from src.models.tools import ToolRuntime
from src.models.tooldefs.helpers import format_result, run_cmd


class CargoTestParams(BaseModel):
    """Parameters for cargo test tool - no user input needed."""


async def action(runtime: ToolRuntime, params: CargoTestParams) -> dict[str, Any]:
    unit = await run_cmd(
        "cargo",
        "test",
        "--test",
        "test_unit",
        "--manifest-path",
        str(runtime.ws / "Cargo.toml"),
        on_output=runtime.on_output,
    )
    ud = float(unit.get("duration_seconds", 0.0))
    if runtime.metrics is not None:
        runtime.metrics.note_cargo_test_unit(unit["stdout"])
        runtime.metrics.add_test_time(ud)

    prop = await run_cmd(
        "cargo",
        "test",
        "--test",
        "test_prop",
        "--manifest-path",
        str(runtime.ws / "Cargo.toml"),
        on_output=runtime.on_output,
    )
    pd = float(prop.get("duration_seconds", 0.0))
    if runtime.metrics is not None:
        runtime.metrics.note_cargo_test_prop(prop["stdout"])
        runtime.metrics.add_test_time(pd)

    combined_exit_code = 0
    if unit["exit_code"] != 0:
        combined_exit_code = unit["exit_code"]
    elif prop["exit_code"] != 0:
        combined_exit_code = prop["exit_code"]

    combined_stdout = "\n".join(
        part for part in (unit.get("stdout", ""), prop.get("stdout", "")) if part
    )
    combined_stderr = "\n".join(
        part for part in (unit.get("stderr", ""), prop.get("stderr", "")) if part
    )

    outcome = runtime.record(
        "cargo_test",
        combined_exit_code,
        combined_stdout,
        combined_stderr,
        duration_seconds=ud + pd,
    )

    if combined_exit_code == 0:
        if runtime.metrics is not None:
            runtime.metrics.note_full_tests_passed(unit["stdout"], prop["stdout"])
    return format_result(
        {
            "exit_code": combined_exit_code,
            "stdout": combined_stdout,
            "stderr": combined_stderr,
            "duration_seconds": ud + pd,
            "pipeline": outcome.to_dict(),
        }
    )


def cargo_test_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: CargoTestParams) -> dict[str, Any]:
        return await action(runtime, params)

    return ToolDef(
        name="cargo_test",
        description="Run `cargo test` on the Rust project in the benchmark workspace. "
        "PREREQUISITE: cargo_build must have succeeded (exit_code 0) first. "
        "Returns exit_code and stdout on success. On failure returns "
        "exit_code, stdout, and stderr.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=CargoTestParams,
    )
