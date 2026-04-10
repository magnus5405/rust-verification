
from __future__ import annotations


from pydantic import BaseModel


from src.models.tooldefs.types import ToolDef
from src.models.tools import ToolRuntime
from src.models.tooldefs.helpers import format_result, run_cmd

class CargoTestParams(BaseModel):
    """Parameters for cargo test tool - no user input needed."""    

async def action(runtime: ToolRuntime, params: CargoTestParams) -> dict:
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
    #TODO: Refactor as part of pipeline refactor
    '''state.record(
        "cargo_test_unit",
        unit["exit_code"],
        unit["stdout"],
        unit["stderr"],
        duration_seconds=ud,
    )
    if unit["exit_code"] != 0:
        state.tests_passed = False
        return _format_result(unit)'''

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

    #TODO: Refactor as part of pipeline refactor
    '''state.record(
        "cargo_test_prop",
        prop["exit_code"],
        prop["stdout"],
        prop["stderr"],
        duration_seconds=pd,
    )
    state.tests_passed = prop["exit_code"] == 0
    if prop["exit_code"] == 0:
        # state.note_tests_passed()
        if metrics is not None:
            metrics.note_full_tests_passed(unit["stdout"], prop["stdout"])'''
    return format_result(prop)

def cargo_test_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: CargoTestParams) -> dict:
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