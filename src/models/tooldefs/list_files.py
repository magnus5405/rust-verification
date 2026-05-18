from __future__ import annotations

from typing import Any
import time

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import add_pipeline_notification, safe_resolve
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class ListFilesParams(BaseModel):
    """Parameters for listing files in the workspace."""

    path: str = Field(
        default=".",
        description="Relative directory path within the workspace to list",
    )


async def list_files(runtime: ToolRuntime, params: ListFilesParams) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    target = safe_resolve(runtime.ws, params.path)
    if not target.is_dir():
        outcome = runtime.record(
            tool_name="list_files",
            exit_code=1,
            stdout="",
            stderr=f"Not a directory: {params.path}",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({"error": f"Not a directory: {params.path}"}, outcome)

    entries = []
    for child in sorted(target.iterdir()):
        name = child.name + ("/" if child.is_dir() else "")
        entries.append(name)

    outcome = runtime.record(
        tool_name="list_files",
        exit_code=0,
        stdout="\n".join(entries),
        stderr="",
        duration_seconds=time.monotonic() - start_time_seconds,
    )
    return add_pipeline_notification({"path": params.path, "entries": entries}, outcome)


def list_files_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ListFilesParams) -> dict[str, Any]:
        return await list_files(runtime, params)

    return ToolDef(
        name="list_files",
        description=(
            "List files and directories in the benchmark workspace. "
            "Use relative paths like '.' or 'src'. "
            "Returns a list of names (directories end with /)."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ListFilesParams,
    )
