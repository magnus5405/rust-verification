from __future__ import annotations

from pydantic import BaseModel

from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class ListTasksParams(BaseModel):
    """Parameters for listing available tasks."""


async def list_tasks(_runtime: ToolRuntime, _params: ListTasksParams) -> dict:
    """List available tasks in the benchmark workspace."""
    raise NotImplementedError("list_tasks is not implemented yet")


def list_tasks_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ListTasksParams) -> dict:
        return await list_tasks(runtime, params)

    return ToolDef(
        name="list_tasks",
        description="List available benchmark tasks.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ListTasksParams,
    )
