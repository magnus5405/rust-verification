from __future__ import annotations
from pathlib import Path

import pytest

from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ToolRequest,
    ToolRequestArgs,
    ToolRequestResultKind,
)
from src.models.request_handler import StateAwareToolRequestHandler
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
async def test_list_tasks_lists_all_mock_pipeline_tasks(tmp_path: Path) -> None:
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    tooldef = list_tasks_tool(mock_runtime)
    result = await tooldef.callable(ListTasksParams())

    assert result["tasks"] == "\n".join(mock_pipeline.get_step_descriptions())


@pytest.mark.asyncio
async def test_get_current_task_description_returns_active_task_description(
    tmp_path: Path,
) -> None:
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    tooldef = get_current_task_description_tool(mock_runtime)
    result = await tooldef.callable(GetCurrentTaskDescriptionParams())

    assert result["description"] == mock_pipeline.get_current_task_description()


@pytest.mark.asyncio
async def test_advance_to_next_task_moves_active_step_forward(tmp_path: Path) -> None:
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)
    assert mock_pipeline.get_current_step_index() == 0

    mock_pipeline.current_stage_passed = True

    tooldef = advance_to_next_task_tool(mock_runtime)
    _ = await tooldef.callable(AdvanceToNextTaskParams())

    assert mock_pipeline.get_current_step_index() == 1


@pytest.mark.asyncio
async def test_return_to_previous_task_moves_active_step_backward(tmp_path: Path) -> None:
    mock_pipeline, _handler, mock_runtime, _runner = build_mock_pipeline_handler_runtime_runner(tmp_path)

    mock_pipeline.current_stage_passed = True

    advance_tool = advance_to_next_task_tool(mock_runtime)
    await advance_tool.callable(AdvanceToNextTaskParams())
    assert mock_pipeline.get_current_step_index() == 1

    return_tool = return_to_previous_task_tool(mock_runtime)
    _ = await return_tool.callable(ReturnToPreviousTaskParams())

    assert mock_pipeline.get_current_step_index() == 0


def test_read_file_is_allowed_in_first_stage_of_mock_pipeline(tmp_path: Path) -> None:
    """
    Test that read_file is allowed to be used in the first stage of the mock pipeline.
    
    Uses the mock_pipeline which has two stages:
    - prepare (stage 0): allows tools [view, write_file]
    - verify (stage 1): allows tools [write_file, cargo_build]
    
    read_file should be globally allowed and permitted in the first stage.
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Create handler
    handler = StateAwareToolRequestHandler(
        logger=lambda x: None,
        pipeline=pipeline,
        workspace_root=tmp_path,
    )
    
    # Ensure we're in the "prepare" stage (active_step=0)
    assert pipeline.get_current_step_index() == 0
    assert pipeline.current_stage_name() == "prepare"
    
    
    # Create a read_file request for a file in the workspace
    request = ToolRequest(
        name="read_file",
        tool_call_id="test-read-file-1",
        arguments=ToolRequestArgs(
            paths=["src/lib.rs"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the result is allowed
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert result.message == ""
    assert "prepare" in result.feedback
    assert "Approved" in result.feedback

def test_advance_to_next_task_is_allowed_initially_when_goal_is_NONE(tmp_path: Path) -> None:
    # Load mock pipeline
    pipeline, _, runtime, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    
    # Ensure we're in the "prepare" stage (active_step=0)
    assert pipeline.current_stage_name() == "prepare"
    assert pipeline.get_current_step_index() == 0
    
    # Create a advance_to_next_task request for a file in the workspace
    runtime.record(
        tool_name="advance_to_next_task",
        exit_code=0,
        stdout="",
        stderr="",
        duration_seconds=0.1,
    )
    
    # Assert that we advance to the next stage
    assert pipeline.current_stage_name() == "verify"
    assert pipeline.get_current_step_index() == 1