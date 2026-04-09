
from __future__ import annotations


from pydantic import BaseModel

from src.models.tooldefs.helpers import default_lake_dir, run_cmd
from src.models.tools import ToolRuntime



class CargoHaxIntoLeanParams(BaseModel):
    """Parameters for cargo hax into lean tool - no user input needed."""

async def cargo_hax_into_lean(runtime: ToolRuntime, params: CargoHaxIntoLeanParams) -> dict:

    raw = await run_cmd(
        "cargo",
        "hax",
        "into",
        "lean",
        cwd=runtime.ws,
        timeout=120,
        on_output=runtime.on_output,
    )
    hd = float(raw.get("duration_seconds", 0.0))
    if runtime.metrics is not None:
        runtime.metrics.add_hax_translation_time(hd)

    #TODO: Refactor as part of pipeline refactor
    '''state.record(
        "cargo_hax_into_lean",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=hd,
    )
    result = _format_result(raw)
    state.hax_passed = raw["exit_code"] == 0'''
    if raw["exit_code"] == 0:
        default_lake_dir(runtime.ws, "proofs")
        #result["generated_lakefile"] = _ensure_hax_lakefile(runtime.ws, lean_dir)
        #result["lean_project_dir"] = str(lean_dir.relative_to(runtime.ws))
    return None