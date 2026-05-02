"""Shared test doubles and helpers used across the test suite."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from src.benchmark.pipeline import Pipeline
from src.models.model_interface import ToolRequest, ToolRequestResult, ToolRequestResultKind
from src.models.request_handler import ToolRequestHandler
from src.models.tooldefs.helpers import SpecialistRunner
from src.models.tools import ToolRuntime

def make_specialist_mock_runner() -> SpecialistRunner:
    """Create a spy for the SpecialistRunner that records calls and returns a fixed response."""

    async def specialist_mock_runner(specialist_name: str, prompt: str):
        return {"content": "Here are some Rust tests:\n```rust\n// Rust test code\n```\n"}

    return specialist_mock_runner

def build_mock_pipeline_handler_runtime_runner(path: Path):
    mock_pipeline = Pipeline.load("mock_pipeline", path)
    mock_runner = make_specialist_mock_runner()
    mock_runtime = ToolRuntime(pipeline=mock_pipeline, logger = lambda x: None, specialist_runner = mock_runner, workspace=path, metrics=None, on_output=None)
    mock_handler = AutoAllowToolRequestHandler(logger= lambda x: None, pipeline=mock_pipeline, workspace_root=path)
    return (mock_pipeline, mock_handler, mock_runtime, mock_runner)


class AutoAllowToolRequestHandler(ToolRequestHandler):
    """Test double that always approves tool requests."""

    def __init__(self, logger: Callable[[str], None], pipeline: Pipeline, workspace_root: Path) -> None:
        self._logger = logger
        self._pipeline: Pipeline = pipeline
        self._workspace_root: Path = workspace_root

    def handle_request(
        self,
        request: ToolRequest,
        logger: Callable[[str], None] | None = None,
    ) -> ToolRequestResult:
        """Return an allowed request result for every tool call."""
        del logger

        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        result.rules = [f"Automatically allowed for test double: {request.get_tool_name()}"]
        result.feedback = f"Approved '{request.get_tool_name()}'."
        result.message = ""
        result.path = "/"
        return result


__all__ = ["AutoAllowToolRequestHandler"]