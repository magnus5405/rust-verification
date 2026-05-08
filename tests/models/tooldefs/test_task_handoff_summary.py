"""Unit and integration tests for task_handoff_summary tool definitions.

Tests cover:
- task_handoff_summary: recording a task summary to the pipeline task_log
- list_previous_task_summaries: listing summaries with valid/invalid amounts
- get_task_summary: retrieving a specific summary by index (valid and out-of-bounds)
- Integration: binding tools to a ToolRuntime backed by a real Pipeline and
  verifying end-to-end behavior.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.pipeline import Pipeline, PipelineStep
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.models.tools import ToolRuntime
from src.models.tooldefs.task_handoff_summary import (
    GetTaskSummaryParams,
    ListPreviousTaskSummariesParams,
    TaskHandoffSummaryParams,
    get_task_summary,
    get_task_summary_tool,
    list_previous_task_summaries,
    list_previous_task_summaries_tool,
    task_handoff_summary,
    task_handoff_summary_tool,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_pipeline(tmp_path: Path) -> Pipeline:
    """Construct a minimal Pipeline with a single step for testing."""
    step = PipelineStep(
        stage_name="test_stage",
        title="Test Stage",
        prompt="Run tests.",
        tools=["task_handoff_summary", "list_previous_task_summaries", "get_task_summary"],
        skills=[],
        allowed_paths=[],
        allowed_files=[],
        goal="",
    )
    pipeline = Pipeline(
        name="test_pipeline",
        workspace_root=tmp_path,
        turn_type=BenchmarkTurnType.CONTINUOUS,
        pipeline_steps=[step],
    )
    # Reset the shared class-level task_log to isolate tests.
    pipeline.task_log = []
    return pipeline


def _make_runtime(tmp_path: Path) -> ToolRuntime:
    """Construct a ToolRuntime backed by a minimal Pipeline."""
    return ToolRuntime(workspace=tmp_path, pipeline=_make_pipeline(tmp_path))


# ---------------------------------------------------------------------------
# Unit tests: task_handoff_summary
# ---------------------------------------------------------------------------


class TestTaskHandoffSummary:
    """Tests for the task_handoff_summary tool function."""

    @pytest.mark.asyncio
    async def test_records_summary_to_task_log(self, tmp_path: Path) -> None:
        """A summary should be appended to the pipeline's task_log."""
        runtime = _make_runtime(tmp_path)
        params = TaskHandoffSummaryParams(
            name="Write tests",
            summary="Wrote 5 unit tests covering edge cases.",
        )

        result = await task_handoff_summary(runtime, params)

        assert len(runtime.pipeline.task_log) == 1
        assert runtime.pipeline.task_log[0] == (
            "Write tests",
            "Wrote 5 unit tests covering edge cases.",
        )

    @pytest.mark.asyncio
    async def test_returns_success_message(self, tmp_path: Path) -> None:
        """The result should contain a success message.
        add_pipeline_notification strips pipeline key when outcome message is empty
        (task_handoff_summary does not trigger auto-advancement)."""
        runtime = _make_runtime(tmp_path)
        params = TaskHandoffSummaryParams(
            name="Task A", summary="Completed task A."
        )

        result = await task_handoff_summary(runtime, params)

        assert result["message"] == "Task handoff summary recorded for task: Task A"
        # pipeline key is stripped because outcome has no user-visible message
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_multiple_summaries_are_appended_in_order(self, tmp_path: Path) -> None:
        """Multiple calls should append summaries in call order (oldest first)."""
        runtime = _make_runtime(tmp_path)

        await task_handoff_summary(
            runtime, TaskHandoffSummaryParams(name="Task 1", summary="First.")
        )
        await task_handoff_summary(
            runtime, TaskHandoffSummaryParams(name="Task 2", summary="Second.")
        )
        await task_handoff_summary(
            runtime, TaskHandoffSummaryParams(name="Task 3", summary="Third.")
        )

        assert len(runtime.pipeline.task_log) == 3
        assert runtime.pipeline.task_log[0] == ("Task 1", "First.")
        assert runtime.pipeline.task_log[1] == ("Task 2", "Second.")
        assert runtime.pipeline.task_log[2] == ("Task 3", "Third.")

    @pytest.mark.asyncio
    async def test_records_pipeline_stage_record(self, tmp_path: Path) -> None:
        """The pipeline log should contain a stage record for the tool call."""
        runtime = _make_runtime(tmp_path)
        params = TaskHandoffSummaryParams(
            name="Log test", summary="Testing record."
        )

        await task_handoff_summary(runtime, params)

        assert len(runtime.pipeline.log) == 1
        record = runtime.pipeline.log[0]
        assert record.tool_name == "task_handoff_summary"
        assert record.exit_code == 0
        assert "Task handoff summary recorded" in record.stdout
        assert record.stderr == ""


# ---------------------------------------------------------------------------
# Unit tests: list_previous_task_summaries
# ---------------------------------------------------------------------------


class TestListPreviousTaskSummaries:
    """Tests for the list_previous_task_summaries tool function."""

    @pytest.mark.asyncio
    async def test_returns_formatted_string_most_recent_first(self, tmp_path: Path) -> None:
        """pipeline.list_previous_task_summaries returns a formatted string,
        most recent first. The tool wraps it in {"summaries": <string>}."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [
            ("Task 1", "Summary 1"),
            ("Task 2", "Summary 2"),
            ("Task 3", "Summary 3"),
        ]

        result = await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=2)
        )

        assert "summaries" in result
        assert result["summaries"] == "0: Task 3\n1: Task 2"

    @pytest.mark.asyncio
    async def test_returns_all_when_amount_exceeds_log_size(self, tmp_path: Path) -> None:
        """When amount > len(task_log), all entries are returned (most recent first)."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [("A", "a"), ("B", "b")]

        result = await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=10)
        )

        assert result["summaries"] == "0: B\n1: A"

    @pytest.mark.asyncio
    async def test_returns_empty_string_for_empty_log(self, tmp_path: Path) -> None:
        """An empty task_log should yield an empty string."""
        runtime = _make_runtime(tmp_path)

        result = await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=5)
        )

        assert result["summaries"] == ""

    @pytest.mark.asyncio
    async def test_amount_zero_returns_error(self, tmp_path: Path) -> None:
        """amount=0 triggers pipeline.list_previous_task_summaries to return
        exit_code=1. The tool returns a generic error message."""
        runtime = _make_runtime(tmp_path)

        result = await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=0)
        )

        assert "error" in result
        assert result["error"] == "Error retrieving previous task summaries."
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_negative_amount_returns_error(self, tmp_path: Path) -> None:
        """A negative amount triggers exit_code=1 from the pipeline."""
        runtime = _make_runtime(tmp_path)

        result = await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=-3)
        )

        assert "error" in result
        assert result["error"] == "Error retrieving previous task summaries."
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_success_result_includes_stdout(self, tmp_path: Path) -> None:
        """The success path should record a pipeline stage entry."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [("X", "x"), ("Y", "y"), ("Z", "z")]

        await list_previous_task_summaries(
            runtime, ListPreviousTaskSummariesParams(amount=2)
        )

        record = runtime.pipeline.log[0]
        assert "Retrieved previous task summaries" in record.stdout
        assert record.exit_code == 0


# ---------------------------------------------------------------------------
# Unit tests: get_task_summary
# ---------------------------------------------------------------------------


class TestGetTaskSummary:
    """Tests for the get_task_summary tool function."""

    @pytest.mark.asyncio
    async def test_retrieves_summary_text_by_index(self, tmp_path: Path) -> None:
        """pipeline.get_previous_task_summary returns (summary_text, exit_code).
        The tool wraps it in {"summary": <text>}.
        add_pipeline_notification strips pipeline key when outcome message is empty."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [
            ("Task A", "Summary A"),
            ("Task B", "Summary B"),
            ("Task C", "Summary C"),
        ]

        # Index 1 → task_log[-1 - 1] = task_log[-2] → ("Task B", "Summary B")
        # get_previous_task_summary returns task_log[-2][1] = "Summary B"
        result = await get_task_summary(runtime, GetTaskSummaryParams(index=1))

        assert "summary" in result
        assert result["summary"] == "Summary B"
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_index_zero_retrieves_most_recent(self, tmp_path: Path) -> None:
        """Index 0 → task_log[-1], the most recent entry's summary text."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [
            ("First", "First summary"),
            ("Second", "Second summary"),
        ]

        result = await get_task_summary(runtime, GetTaskSummaryParams(index=0))

        assert result["summary"] == "Second summary"

    @pytest.mark.asyncio
    async def test_out_of_bounds_index_returns_error(self, tmp_path: Path) -> None:
        """An index beyond the log size should return an error.
        add_pipeline_notification strips pipeline key for error outcomes."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [("Only", "Only summary")]

        result = await get_task_summary(runtime, GetTaskSummaryParams(index=5))

        assert "error" in result
        assert "Error retrieving task summary at index 5" in result["error"]
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_empty_log_returns_error(self, tmp_path: Path) -> None:
        """Any index on an empty log should return an error."""
        runtime = _make_runtime(tmp_path)

        result = await get_task_summary(runtime, GetTaskSummaryParams(index=0))

        assert "error" in result
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_success_records_pipeline_log(self, tmp_path: Path) -> None:
        """A successful retrieval should record a pipeline stage entry."""
        runtime = _make_runtime(tmp_path)
        runtime.pipeline.task_log = [("T", "S")]

        await get_task_summary(runtime, GetTaskSummaryParams(index=0))

        record = runtime.pipeline.log[0]
        assert record.tool_name == "get_task_summary"
        assert record.exit_code == 0
        assert "Retrieved task summary at index 0" in record.stdout


# ---------------------------------------------------------------------------
# ToolDef factory tests
# ---------------------------------------------------------------------------


class TestTaskHandoffSummaryToolDef:
    """Tests for the ToolDef factory functions."""

    def test_task_handoff_summary_tool_creates_tooldef(self, tmp_path: Path) -> None:
        """The factory should return a properly configured ToolDef."""
        runtime = _make_runtime(tmp_path)
        tool = task_handoff_summary_tool(runtime)

        assert tool.name == "task_handoff_summary"
        assert "Record a summary" in tool.description
        assert tool.runtime is runtime
        assert tool.paramtypes is TaskHandoffSummaryParams

    def test_list_previous_task_summaries_tool_creates_tooldef(self, tmp_path: Path) -> None:
        """The factory should return a properly configured ToolDef."""
        runtime = _make_runtime(tmp_path)
        tool = list_previous_task_summaries_tool(runtime)

        assert tool.name == "list_previous_task_summaries"
        assert "List summaries of previous tasks" in tool.description
        assert tool.runtime is runtime
        assert tool.paramtypes is ListPreviousTaskSummariesParams

    def test_get_task_summary_tool_creates_tooldef(self, tmp_path: Path) -> None:
        """The factory should return a properly configured ToolDef."""
        runtime = _make_runtime(tmp_path)
        tool = get_task_summary_tool(runtime)

        assert tool.name == "get_task_summary"
        assert "Get the summary of a previous task" in tool.description
        assert tool.runtime is runtime
        assert tool.paramtypes is GetTaskSummaryParams


# ---------------------------------------------------------------------------
# Integration tests: tools bound to runtime via ToolDef.callable
# ---------------------------------------------------------------------------


class TestTaskHandoffSummaryIntegration:
    """End-to-end tests calling tools through their ToolDef wrappers."""

    @pytest.mark.asyncio
    async def test_record_and_list_roundtrip(self, tmp_path: Path) -> None:
        """Record summaries, then list them and verify formatted output."""
        runtime = _make_runtime(tmp_path)
        record_tool = task_handoff_summary_tool(runtime)
        list_tool = list_previous_task_summaries_tool(runtime)

        await record_tool.callable(
            TaskHandoffSummaryParams(name="Step 1", summary="First step done.")
        )
        await record_tool.callable(
            TaskHandoffSummaryParams(name="Step 2", summary="Second step done.")
        )
        await record_tool.callable(
            TaskHandoffSummaryParams(name="Step 3", summary="Third step done.")
        )

        result = await list_tool.callable(ListPreviousTaskSummariesParams(amount=3))

        assert result["summaries"] == "0: Step 3\n1: Step 2\n2: Step 1"

    @pytest.mark.asyncio
    async def test_record_and_get_specific_roundtrip(self, tmp_path: Path) -> None:
        """Record summaries, then retrieve specific ones by index."""
        runtime = _make_runtime(tmp_path)
        record_tool = task_handoff_summary_tool(runtime)
        get_tool = get_task_summary_tool(runtime)

        await record_tool.callable(
            TaskHandoffSummaryParams(name="Oldest", summary="Oldest summary.")
        )
        await record_tool.callable(
            TaskHandoffSummaryParams(name="Middle", summary="Middle summary.")
        )
        await record_tool.callable(
            TaskHandoffSummaryParams(name="Newest", summary="Newest summary.")
        )

        # Index 0 → most recent summary text
        result = await get_tool.callable(GetTaskSummaryParams(index=0))
        assert result["summary"] == "Newest summary."

        # Index 1 → second most recent
        result = await get_tool.callable(GetTaskSummaryParams(index=1))
        assert result["summary"] == "Middle summary."

        # Index 2 → oldest
        result = await get_tool.callable(GetTaskSummaryParams(index=2))
        assert result["summary"] == "Oldest summary."

    @pytest.mark.asyncio
    async def test_full_workflow_with_minimal_pipeline(self, tmp_path: Path) -> None:
        """Exercise the full record → list → get workflow with a minimal pipeline."""
        runtime = _make_runtime(tmp_path)
        record_tool = task_handoff_summary_tool(runtime)
        list_tool = list_previous_task_summaries_tool(runtime)
        get_tool = get_task_summary_tool(runtime)

        # Record two summaries
        r1 = await record_tool.callable(
            TaskHandoffSummaryParams(name="Prepare", summary="Prepared workspace.")
        )
        assert "message" in r1

        r2 = await record_tool.callable(
            TaskHandoffSummaryParams(name="Verify", summary="Verified output.")
        )
        assert "message" in r2

        # List the last 2 summaries (formatted string)
        list_result = await list_tool.callable(ListPreviousTaskSummariesParams(amount=2))
        assert list_result["summaries"] == "0: Verify\n1: Prepare"

        # Get the most recent (summary text only)
        get_result = await get_tool.callable(GetTaskSummaryParams(index=0))
        assert get_result["summary"] == "Verified output."

        # Out-of-bounds get
        err_result = await get_tool.callable(GetTaskSummaryParams(index=10))
        assert "error" in err_result
        assert "pipeline" not in err_result

        # Invalid list amount
        err_list = await list_tool.callable(ListPreviousTaskSummariesParams(amount=0))
        assert "error" in err_list
        assert "pipeline" not in err_list



    @pytest.mark.asyncio
    async def test_pipeline_notification_stripped_on_success(self, tmp_path: Path) -> None:
        """Successful tool calls have pipeline key stripped by add_pipeline_notification
        because none of these tools trigger auto-advancement (outcome message is empty)."""
        runtime = _make_runtime(tmp_path)
        tool = task_handoff_summary_tool(runtime)

        result = await tool.callable(
            TaskHandoffSummaryParams(name="Notify", summary="Testing notifications.")
        )

        assert "message" in result
        assert result["message"] == "Task handoff summary recorded for task: Notify"
        assert "pipeline" not in result

    @pytest.mark.asyncio
    async def test_pipeline_notification_stripped_on_error(self, tmp_path: Path) -> None:
        """Error outcomes have pipeline key stripped by add_pipeline_notification
        because the outcome message is empty."""
        runtime = _make_runtime(tmp_path)
        tool = list_previous_task_summaries_tool(runtime)

        result = await tool.callable(ListPreviousTaskSummariesParams(amount=-1))

        assert "error" in result
        assert "pipeline" not in result
