
from __future__ import annotations


from pydantic import BaseModel

from src.models.tooldefs.helpers import format_result, run_cmd
from src.models.tools import ToolRuntime


class CargoBuildParams(BaseModel):
    """Parameters for cargo build tool - no user input needed."""

async def cargo_build(runtime: ToolRuntime, params: CargoBuildParams) -> dict:
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs with write_file first."
            ),
        }
    raw = await run_cmd(
        "cargo",
        "build",
        "--manifest-path",
        str(runtime.ws / "Cargo.toml"),
        on_output=runtime.on_output,
    )
    float(raw.get("duration_seconds", 0.0))
    #if metrics is not None:
    #    metrics.add_cargo_build_time(bd, state.hax_annotations_present_once)
    #state.record(
    #    "cargo_build",
    #    raw["exit_code"],
    #    raw["stdout"],
    #    raw["stderr"],
    #     duration_seconds=bd,
    #)
    #state.build_passed = raw["exit_code"] == 0
    return format_result(raw)