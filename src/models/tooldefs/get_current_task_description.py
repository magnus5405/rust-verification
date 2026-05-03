from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class GetCurrentTaskDescriptionParams(BaseModel):
    """Parameters for getting the current task description."""


async def get_current_task_description(
    _runtime: ToolRuntime,
    _params: GetCurrentTaskDescriptionParams,
) -> dict[str, Any]:
    """Get the description of the current task in the benchmark workflow."""
    description = _runtime.pipeline.get_current_task_description()
    return {"description": description}


def get_current_task_description_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: GetCurrentTaskDescriptionParams) -> dict[str, Any]:
        return await get_current_task_description(runtime, params)

    return ToolDef(
        name="get_current_task_description",
        description="Get the description of the current benchmark task.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=GetCurrentTaskDescriptionParams,
    )
