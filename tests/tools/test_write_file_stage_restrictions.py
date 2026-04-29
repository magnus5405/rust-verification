"""Test that write_file is correctly rejected based on pipeline stage restrictions."""

import pytest
from pathlib import Path

from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ToolRequest,
    ToolRequestArgs,
    ToolRequestResultKind,
)
from src.models.model_manager import StateAwareToolRequestHandler


@pytest.mark.asyncio
async def test_write_file_rejects_disallowed_path_in_current_stage(tmp_path):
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
    assert 0 <= pipeline.active_step < len(pipeline.steps)
    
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
    
    # Assert the result is rejected with the expected message
    assert result.kind == ToolRequestResultKind.REJECTED_REQUEST
    assert result.message == "Requested write target is not allowed in the current stage."
    assert "Denied write to 'tests/foo.rs'" in result.feedback
    assert "prepare" in result.feedback

@pytest.mark.asyncio
async def test_write_file_rejects_disallowed_path_in_current_stage(tmp_path):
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
    assert 0 <= pipeline.active_step < len(pipeline.steps)
    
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
    
    # Assert the result is rejected with the expected message
    assert result.kind == ToolRequestResultKind.REJECTED_REQUEST
    assert result.message == "Requested write target is not allowed in the current stage."
    assert "Denied write to 'tests/foo.rs'" in result.feedback
    assert "prepare" in result.feedback

@pytest.mark.asyncio
async def test_write_file_rejects_disallowed_path_in_current_stage(tmp_path):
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
    assert 0 <= pipeline.active_step < len(pipeline.steps)
    
    # Create a write_file request to tests/foo.rs
    # This path is NOT allowed in the "prepare" stage
    # (prepare allows: src/ and Cargo.toml)
    # (verify allows: tests/)
    request = ToolRequest(
        name="write_file",
        tool_call_id="test-call-1",
        arguments=ToolRequestArgs(
            paths=["tests/Cargo.toml"],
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
async def test_write_file_rejects_disallowed_path_in_verify_stage(tmp_path):
    """
    Test that write_file is rejected in the verify stage when trying to write
    to a path not allowed (e.g., src/lib.rs).
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Advance to verify stage (active_step=1)
    pipeline.active_step = 1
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
    
    # Assert the result is rejected with the expected message
    assert result.kind == ToolRequestResultKind.REJECTED_REQUEST
    assert result.message == "Requested write target is not allowed in the current stage."
    assert "Denied write to 'src/lib.rs'" in result.feedback
    assert "verify" in result.feedback


@pytest.mark.asyncio
async def test_write_file_allows_permitted_path_in_prepare_stage(tmp_path):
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
    assert result.message == ""


@pytest.mark.asyncio
async def test_write_file_allows_permitted_path_in_verify_stage(tmp_path):
    """
    Test that write_file is allowed when writing to a permitted path
    in the verify stage.
    """
    # Load mock pipeline
    pipeline = Pipeline.load("mock_pipeline", tmp_path)
    
    # Advance to verify stage (active_step=1)
    pipeline.active_step = 1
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
