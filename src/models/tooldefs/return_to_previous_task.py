from __future__ import annotations

from pydantic import BaseModel

from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class ReturnToPreviousTaskParams(BaseModel):
    """Parameters for returning to the previous task."""


async def return_to_previous_task(
    _runtime: ToolRuntime,
    _params: ReturnToPreviousTaskParams,
) -> dict:
    """Return to the previous task in the benchmark workflow."""
    _runtime.record(
        "return_to_previous_task",
        0,
        "",
        "",
        duration_seconds=0.0,
    )
    return {}


def return_to_previous_task_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ReturnToPreviousTaskParams) -> dict:
        return await return_to_previous_task(runtime, params)

    return ToolDef(
        name="return_to_previous_task",
        description="Return to the previous benchmark task.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ReturnToPreviousTaskParams,
    )
