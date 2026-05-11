"""Test that write_file is correctly rejected based on pipeline stage restrictions."""
# mypy: disable-error-code="arg-type"

from pathlib import Path

import pytest

from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ToolRequest,
    ToolRequestArgs,
    ToolRequestResultKind,
)
from src.models.request_handler import StateAwareToolRequestHandler
from src.models.tools import create_benchmark_tools
from src.models.tooldefs.write_file import WriteFileParams


async def _noop_specialist_runner(_tool: str, _prompt: str) -> dict[str, object]:
    return {"content": "", "error": None}


@pytest.mark.asyncio
async def test_write_file_rejects_disallowed_path_in_current_stage(tmp_path: Path) -> None:
    """
    Test that write_file is rejected when trying to write to a path
    not allowed in the current pipeline stage.
    
    Uses the mock_pipeline which has two stages:
    - prepare: allows writes to src/ and Cargo.toml
    - verify: allows writes to tests/ only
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
    assert pipeline.current_stage_name() == "prepare"
    assert pipeline.get_current_step_index() == 0
    
    # Create a write_file request to tests/foo.rs
    # This path is NOT allowed in the "prepare" stage
    # (prepare allows: src/ and Cargo.toml)
    # (verify allows: tests/)
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-1",
        arguments=ToolRequestArgs(
            paths=["tests/foo.rs"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the request is approved so the guarded tool returns recoverable feedback.
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert result.message == "Requested write target is not allowed in the current stage."
    assert "Denied write to 'tests/foo.rs'" in result.feedback
    assert "prepare" in result.feedback

@pytest.mark.asyncio
async def test_write_file_accepts_allowed_path_in_current_stage(tmp_path: Path) -> None:
    """
    Test that write_file is accepted when trying to write to a path
    allowed in the current pipeline stage.

    Uses the mock_pipeline which has two stages:
    - prepare: allows writes to src/ and Cargo.toml
    - verify: allows writes to tests/ only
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
    assert pipeline.current_stage_name() == "prepare"
    assert 0 <= pipeline.get_current_step_index() < len(pipeline.steps)
    
    # Create a write_file request to Cargo.toml
    # This path is NOT allowed in the "prepare" stage
    # (prepare allows: src/ and Cargo.toml)
    # (verify allows: tests/)
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-1",
        arguments=ToolRequestArgs(
            paths=["Cargo.toml"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the result is rejected with the expected message
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST
    #assert result.message == "Requested write target is not allowed in the current stage."
    #assert "Denied write to 'tests/Cargo.toml'" in result.feedback
    #assert "prepare" in result.feedback


@pytest.mark.asyncio
async def test_write_file_rejects_disallowed_path_in_verify_stage(tmp_path: Path) -> None:
    """
    Test that write_file is rejected in the verify stage when trying to write
    to a path not allowed (e.g., src/lib.rs).
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Advance to verify stage (active_step=1)
    pipeline.change_task(1)
    assert pipeline.current_stage_name() == "verify"
    
    # Create handler
    handler = StateAwareToolRequestHandler(
        logger=lambda x: None,
        pipeline=pipeline,
        workspace_root=tmp_path,
    )
    
    # Create a write_file request to src/lib.rs
    # This path is NOT allowed in the "verify" stage
    # (verify allows: tests/ only)
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-2",
        arguments=ToolRequestArgs(
            paths=["src/lib.rs"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the request is approved so the guarded tool returns recoverable feedback.
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert result.message == "Requested write target is not allowed in the current stage."
    assert "Denied write to 'src/lib.rs'" in result.feedback
    assert "verify" in result.feedback


@pytest.mark.asyncio
async def test_write_file_allows_permitted_path_in_prepare_stage(tmp_path: Path) -> None:
    """
    Test that write_file is allowed when writing to a permitted path
    in the current pipeline stage.
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Ensure we're in the "prepare" stage (active_step=0)
    assert pipeline.current_stage_name() == "prepare"
    
    # Create handler
    handler = StateAwareToolRequestHandler(
        logger=lambda x: None,
        pipeline=pipeline,
        workspace_root=tmp_path,
    )
    
    # Create a write_file request to src/lib.rs
    # This path IS allowed in the "prepare" stage
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-3",
        arguments=ToolRequestArgs(
            paths=["src/lib.rs"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the result is allowed
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST


@pytest.mark.asyncio
async def test_write_file_tool_guard_returns_recoverable_stage_error(tmp_path: Path) -> None:
    tools, _pipeline = create_benchmark_tools(
        tmp_path,
        pipeline_mode="mock_pipeline",
        tool_names={"write_file"},
        specialist_runner=_noop_specialist_runner,
    )
    write_file_tool = next(tool for tool in tools if tool.name == "write_file")

    result = await write_file_tool.callable(
        WriteFileParams(path="tests/foo.rs", content="should not be written")
    )

    assert result["exit_code"] == 1
    assert "cannot write" in result["stderr"]
    assert not (tmp_path / "tests" / "foo.rs").exists()


@pytest.mark.asyncio
async def test_write_file_allows_permitted_path_in_verify_stage(tmp_path: Path) -> None:
    """
    Test that write_file is allowed when writing to a permitted path
    in the verify stage.
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Advance to verify stage (active_step=1)
    pipeline.change_task(1)
    assert pipeline.current_stage_name() == "verify"
    
    # Create handler
    handler = StateAwareToolRequestHandler(
        logger=lambda x: None,
        pipeline=pipeline,
        workspace_root=tmp_path,
    )
    
    # Create a write_file request to tests/test_lib.rs
    # This path IS allowed in the "verify" stage
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-4",
        arguments=ToolRequestArgs(
            paths=["tests/test_lib.rs"],
            skills=[],
        ),
    )
    
    # Handle the request
    result = handler.handle_request(request)
    
    # Assert the result is allowed
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert result.message == ""
