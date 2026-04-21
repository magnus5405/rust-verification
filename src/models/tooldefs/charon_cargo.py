from pydantic import BaseModel

from src.models.tooldefs.helpers import format_result, run_cmd, cargo_crate_name
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime

class CharonCargoParams(BaseModel):
    """Parameters for charon cargo tool - no user input needed."""

#does not work as charon is not in path, welp
async def action(runtime: ToolRuntime, params: CharonCargoParams)  -> dict:

    crate_name = cargo_crate_name(runtime.ws)

    raw = await run_cmd(
        "charon",
        "cargo",
        "--preset=aeneas",
        "--dest-file={}".format(runtime.ws / f"{crate_name}.llbc"),
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
        
    )   
    hd = float(raw.get("duration_seconds", 0.0))
    
    #if runtime.metrics is not None:
        #no charon-specific metric,

    runtime.record(
        "charon_cargo",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=hd,
    )
    return format_result(raw)

def charon_cargo_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: CharonCargoParams) -> dict:
        return await action(runtime, params)

    return ToolDef(
        name="charon_cargo",
        description=(
            "Run `charon cargo --preset=aeneas` from the Rust crate root "
            "(where `Cargo.toml` lives) to translate the crate into LLBC. "
            "The generated `.llbc` file is written in the crate root; by default "
            "it uses the crate name, or you can pass `--dest-file=my_crate.llbc` "
            "to choose the output path and filename. Common flags include "
            "`--exclude=<path>` to skip specific functions or traits, "
            "`--opaque=<path>` to keep items opaque, and "
            "`--translate-all-methods` to include all trait method implementations."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=CharonCargoParams,
    )
