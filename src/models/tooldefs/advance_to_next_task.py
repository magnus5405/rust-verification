from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.models.tooldefs.helpers import add_pipeline_notification
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class AdvanceToNextTaskParams(BaseModel):
    """Parameters for advancing to the next task."""


async def advance_to_next_task(
    _runtime: ToolRuntime,
    _params: AdvanceToNextTaskParams,
) -> dict[str, Any]:
    """Advance to the next task in the benchmark workflow."""
    outcome = _runtime.record(
        "advance_to_next_task",
        0,
        "",
        "",
        duration_seconds=0.0,
    )
    return add_pipeline_notification({}, outcome)


def advance_to_next_task_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: AdvanceToNextTaskParams) -> dict[str, Any]:
        return await advance_to_next_task(runtime, params)

    return ToolDef(
        name="advance_to_next_task",
        description="Advance to the next benchmark task.",
        runtime=runtime,
        callable=callable_fn,
        paramtypes=AdvanceToNextTaskParams,
    )
