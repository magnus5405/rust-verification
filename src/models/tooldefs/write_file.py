
from __future__ import annotations


from pydantic import BaseModel, Field


from src.models.tooldefs.helpers import is_generated_lean_path, safe_resolve, source_has_hax_annotations, workspace_has_tests
from src.models.tooldefs.types import ToolDef
from src.models.tools import ToolRuntime

class WriteFileParams(BaseModel):
    """Parameters for writing a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")
    content: str = Field(description="Full file content to write")


async def write_file(runtime: ToolRuntime, params: WriteFileParams) -> dict:
    target = safe_resolve(runtime.ws, params.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    exit_code = target.write_text(params.content, encoding="utf-8")
    
    runtime.record(
        tool_name="write_file",
        exit_code=exit_code,
        stdout="",
        stderr="",    )
    return {"status": "ok", "path": str(target.relative_to(runtime.ws))}

def write_file_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: WriteFileParams) -> dict:
        return await write_file(runtime, params)

    return ToolDef(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_unit.rs', 'tests/test_prop.rs', etc. "
            "Writing to src/ resets the build - you must re-run cargo_build. "
            "Writing to tests/ resets test status - you must re-run cargo_test."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=WriteFileParams,
    )