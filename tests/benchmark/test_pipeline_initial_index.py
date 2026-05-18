"""Test to isolate the Pipeline index bug where get_current_task_description returns the wrong task description on startup."""

from __future__ import annotations
from pathlib import Path

from src.benchmark.pipeline import Pipeline


def test_get_current_task_description_returns_first_task_description_on_startup(tmp_path: Path) -> None:
    """On pipeline startup, get_current_task_description should return the first task's description."""
    # Load the mock pipeline (as defined in src/benchmark/pipelines/mock_pipeline.yaml)
    pipeline = Pipeline.load("mock_pipeline", workspace_root=tmp_path)

    # Immediately get the current task description without any tool calls
    description = pipeline.get_current_task_description()

    # The first task description in the mock pipeline is "Read the input file."
    expected_first_description = "Mock Stage 1"

    # This assertion should fail if the pipeline's active_step index is off by one (starting at 1 instead of 0)
    assert description == expected_first_description, (
        f"Expected first task description: {expected_first_description!r}, "
        f"but got: {description!r}. This indicates the pipeline's active_step index is incorrect on startup."
    )