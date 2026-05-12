from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.models.tooldefs.helpers import format_result, run_cmd
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class CargoBuildParams(BaseModel):
    """Parameters for cargo build tool - no user input needed."""


async def action(runtime: ToolRuntime, params: CargoBuildParams) -> dict[str, Any]:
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
    bd = float(raw.get("duration_seconds", 0.0))
    if runtime.metrics is not None:
        runtime.metrics.add_cargo_build_time(bd, True)
    outcome = runtime.record(
        "cargo_build",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=bd,
    )
    raw["pipeline"] = outcome.to_dict()
    return format_result(raw)


def cargo_build_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: CargoBuildParams) -> dict[str, Any]:
        return await action(runtime, params)

    return ToolDef(
        name="cargo_build",
        description="Run the `cargo_build` custom tool on the Rust project in the benchmark workspace. "
        "Returns exit_code and stdout on success. On failure returns "
        "exit_code, stdout, and stderr. "
        "PREREQUISITE: src/lib.rs must exist and contain code. "
        "This must succeed (exit_code 0) before cargo_test can be run.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=CargoBuildParams,
    )
