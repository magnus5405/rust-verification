from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import add_pipeline_notification, safe_resolve
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class ReadFileParams(BaseModel):
    """Parameters for reading a file inside the workspace."""
    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")


async def read_file(runtime: ToolRuntime, params: ReadFileParams) -> dict[str, Any]:
    read_t0 = time.monotonic()
    target = safe_resolve(runtime.ws, params.path)
    if not target.exists():
        if runtime.metrics is not None:
            runtime.metrics.add_read_time(time.monotonic() - read_t0)
        outcome = runtime.record(
            tool_name="read_file",
            exit_code=1,
            stdout="",
            stderr=f"File not found: {params.path}",
            duration_seconds=time.monotonic() - read_t0,
        )
        return add_pipeline_notification({"error": f"File not found: {params.path}"}, outcome)
    content = target.read_text(encoding="utf-8", errors="replace")
    if runtime.metrics is not None:
        runtime.metrics.add_read_time(time.monotonic() - read_t0)
    outcome = runtime.record(
        tool_name="read_file",
        exit_code=0,
        stdout=content,
        stderr="",
        duration_seconds=time.monotonic() - read_t0,
    )
    return add_pipeline_notification({"content": content, "path": params.path}, outcome)


def read_file_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ReadFileParams) -> dict[str, Any]:
        return await read_file(runtime, params)

    return ToolDef(
        name="read_file",
        description=(
            "Read the contents of a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs'. Returns the full file text."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ReadFileParams,
    )
