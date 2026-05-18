

from __future__ import annotations
import time
from typing import Any

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import add_pipeline_notification
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class TaskHandoffSummaryParams(BaseModel):
    """Parameters for saving a task summary to the task log"""
    name: str = Field(description="A very short one-line description of the current task, to be included in a log accessible by agents working on subsequent tasks.")
    summary: str = Field(description="A short summary (2-3 lines) of the work done in the current task, to be included in a log accessible by agents working on subsequent tasks.")

class ListPreviousTaskSummariesParams(BaseModel):
    """Parameters for reading task summaries from the task log"""
    amount: int = Field(description="The amount of previous task summary lists to retrieve, ordered from most recent to least recent.")

class GetTaskSummaryParams(BaseModel):
    """Parameters for reading a specific task summary from the task log"""
    index: int = Field(description="The index of the task summary to retrieve, where 1 is the most recent, 2 is the second most recent, etc.")

async def task_handoff_summary(runtime: ToolRuntime, params: TaskHandoffSummaryParams) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    runtime.pipeline.record_task_handoff_summary(params.name, params.summary)

    outcome = runtime.record(
        tool_name="task_handoff_summary",
        exit_code=0,
        stdout=f"Task handoff summary recorded for task: {params.name}",
        stderr="",
        duration_seconds=time.monotonic() - start_time_seconds,

    )
    return add_pipeline_notification({"message": f"Task handoff summary recorded for task: {params.name}"}, outcome)


async def list_previous_task_summaries(runtime: ToolRuntime, params: ListPreviousTaskSummariesParams) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    log, exit_code = runtime.pipeline.list_previous_task_summaries(params.amount)
    if exit_code == 0:
        outcome = runtime.record(
            tool_name="list_previous_task_summaries",
            exit_code=exit_code,
            stdout="Retrieved previous task summaries.",
            stderr="",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({"summaries": log}, outcome)
    else:
        outcome = runtime.record(
            tool_name="list_previous_task_summaries",
            exit_code=exit_code,
            stdout="",
            stderr="Error retrieving previous task summaries.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({"error": "Error retrieving previous task summaries."}, outcome)


async def get_task_summary(runtime: ToolRuntime, params: GetTaskSummaryParams) -> dict[str, Any]:
    start_time_seconds = time.monotonic()
    summary, exit_code = runtime.pipeline.get_previous_task_summary(params.index)

    if exit_code == 0:
        outcome = runtime.record(
            tool_name="get_task_summary",
            exit_code=exit_code,
            stdout=f"Retrieved task summary at index {params.index}.",
            stderr="",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({"summary": summary}, outcome)
    else:
        outcome = runtime.record(
            tool_name="get_task_summary",
            exit_code=exit_code,
            stdout="",
            stderr=f"Error retrieving task summary at index {params.index}.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({"error": f"Error retrieving task summary at index {params.index}."}, outcome)

def task_handoff_summary_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: TaskHandoffSummaryParams) -> dict[str, Any]:
        return await task_handoff_summary(runtime, params)

    return ToolDef(
        name="task_handoff_summary",
        description=(
            "Record a summary of the work done in the current task. "
            "To be included in a log accessible by agents working on subsequent tasks."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=TaskHandoffSummaryParams,
    )

def list_previous_task_summaries_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: ListPreviousTaskSummariesParams) -> dict[str, Any]:
        return await list_previous_task_summaries(runtime, params)

    return ToolDef(
        name="list_previous_task_summaries",
        description=(
            "List summaries of previous tasks, ordered from most recent to least recent. "
            "Takes an amount parameter specifying how many previous task summaries to retrieve."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=ListPreviousTaskSummariesParams,
    )

def get_task_summary_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: GetTaskSummaryParams) -> dict[str, Any]:
        return await get_task_summary(runtime, params)

    return ToolDef(
        name="get_task_summary",
        description=(
            "Get the summary of a previous task specified by an index, where 1 is the most recent task, 2 is the second most recent, etc."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=GetTaskSummaryParams,
    )
