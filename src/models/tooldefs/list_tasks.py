from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class ListTasksParams(BaseModel):
    """Parameters for listing available tasks."""


async def list_tasks(_runtime: ToolRuntime, _params: ListTasksParams) -> dict[str, Any]:
    """List available tasks in the benchmark workspace."""
    tasks = "\n".join(_runtime.pipeline.get_step_descriptions())
    return {"tasks": tasks}


def list_tasks_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ListTasksParams) -> dict[str, Any]:
        return await list_tasks(runtime, params)

    return ToolDef(
        name="list_tasks",
        description="List available benchmark tasks.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ListTasksParams,
    )
