from __future__ import annotations

import pytest

from src.models.tooldefs.advance_to_next_task import (
    AdvanceToNextTaskParams,
    advance_to_next_task_tool,
)
from src.models.tooldefs.get_current_task_description import (
    GetCurrentTaskDescriptionParams,
    get_current_task_description_tool,
)
from src.models.tooldefs.list_tasks import ListTasksParams, list_tasks_tool
from src.models.tooldefs.return_to_previous_task import (
    ReturnToPreviousTaskParams,
    return_to_previous_task_tool,
)
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


@pytest.mark.asyncio
async def test_list_tasks_lists_all_mock_pipeline_tasks(tmp_path):
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    tooldef = list_tasks_tool(mock_runtime)
    result = await tooldef.callable(ListTasksParams())

    assert result["tasks"] == mock_pipeline.get_step_descriptions()
    assert result["current_task_index"] == 0


@pytest.mark.asyncio
async def test_get_current_task_description_returns_active_task_description(tmp_path):
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    tooldef = get_current_task_description_tool(mock_runtime)
    result = await tooldef.callable(GetCurrentTaskDescriptionParams())

    assert result["current_task_index"] == 0
    assert result["description"] == mock_pipeline.get_step_descriptions()[0]


@pytest.mark.asyncio
async def test_advance_to_next_task_moves_active_step_forward(tmp_path):
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)
    assert mock_pipeline.get_current_step_index() == 0

    tooldef = advance_to_next_task_tool(mock_runtime)
    result = await tooldef.callable(AdvanceToNextTaskParams())

    assert mock_pipeline.get_current_step_index() == 1
    assert result["current_task_index"] == 1
    assert result["description"] == mock_pipeline.get_step_descriptions()[1]


@pytest.mark.asyncio
async def test_return_to_previous_task_moves_active_step_backward(tmp_path):
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    advance_tool = advance_to_next_task_tool(mock_runtime)
    await advance_tool.callable(AdvanceToNextTaskParams())
    assert mock_pipeline.get_current_step_index() == 1

    return_tool = return_to_previous_task_tool(mock_runtime)
    result = await return_tool.callable(ReturnToPreviousTaskParams())

    assert mock_pipeline.get_current_step_index() == 0
    assert result["current_task_index"] == 0
    assert result["description"] == mock_pipeline.get_step_descriptions()[0]
