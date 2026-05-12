"""
This tests isolates a bug with sequential-mode benchmarks where some steps are skipped after a new sequential session starts
"""

# mypy: disable-error-code="attr-defined,assignment,truthy-function"
from __future__ import annotations
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkTurnType,
    PipelineType,
)
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import (
    ModelSelectionOption,
    SDKClient,
)
from src.models.model_manager import ModelManager
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import (
    get_mock_benchmark_configuration,
)


def _prepare_workspace(config: Any, tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace" / config.task.benchmark_name
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    config.task.prepared_workspace = workspace
    return workspace


@dataclass
class StageSnapshot:
    """Capture of pipeline state after a session."""

    session_index: int
    stage_name: str
    step_index: int
    goal_tool: str
    current_stage_passed: bool


class _FakeClient(SDKClient):
    """Mock SDK client that tracks models."""

    def __init__(self, model_name: str, models: list[ModelSelectionOption]) -> None:
        super().__init__(model_name=model_name, config=None)
        self._models = models

    def get_token_usage(self) -> Optional[dict[str, int]]:
        return None

    async def create_session(self, session_cfg: Any) -> None:
        del session_cfg
        return None

    async def stop_session(self) -> None:
        return None

    def get_session(self) -> Any:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return list(self._models)


class _SimpleFakeModelManager(ModelManager):
    """Minimal fake model manager for testing."""

    def __init__(self, available_clients: list[str], available_models: dict[str, list[str]]) -> None:
        self._available_clients = available_clients
        self._available_models = available_models
        self._pipeline: Pipeline | None = None

    def get_available_clients(self) -> list[str]:
        return list(self._available_clients)

    def get_client(self, client_id: str) -> SDKClient:
        models = self._available_models.get(client_id, [])
        model_options = [
            ModelSelectionOption(id=model_id, name=model_id, supported_reasoning_efforts=[])
            for model_id in models
        ]
        return _FakeClient(model_name=client_id, models=model_options)

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline


class _GoalToolSessionDouble:
    """
    Session double that records goal tool calls and advances the pipeline.
    
    This double simulates a session that:
    1. Records the goal tool for the current stage with exit code 0
    2. Ends the session after recording one tool
    3. Allows the benchmark controller to see the pipeline advancement
    """

    def __init__(
        self,
        pipeline: Pipeline,
        session_index: int,
        session_snapshots: list[StageSnapshot],
    ) -> None:
        self._pipeline = pipeline
        self._session_index = session_index
        self._session_snapshots = session_snapshots
        self._has_recorded_tool = False

    async def simulate_session(self) -> BenchmarkSessionOutcome:
        """
        Simulate a session by recording the goal tool for the current stage.
        
        Returns an outcome with the updated pipeline state.
        """
        # Capture the stage before recording
        stage_name_before = self._pipeline.current_stage_name()
        step_index_before = self._pipeline.get_current_step_index()

        # Get the goal tool for the current stage
        goal_tool = self._pipeline._current_goal()

        # Record the goal tool with exit code 0 (success)
        if goal_tool and goal_tool != "NONE":
            # Call record on the pipeline, which will handle the advancement
            self._pipeline.record(
                tool_name=goal_tool,
                exit_code=0,  # Success
                stdout="tool executed successfully",
                stderr="",
                duration_seconds=0.0,
            )
            self._has_recorded_tool = True
        else:
            # If no goal tool, just mark stage as passed
            self._pipeline.current_stage_passed = True

        # Capture the stage after recording
        self._pipeline.current_stage_name()
        self._pipeline.get_current_step_index()

        # Record the snapshot
        snapshot = StageSnapshot(
            session_index=self._session_index,
            stage_name=stage_name_before,
            step_index=step_index_before,
            goal_tool=goal_tool or "NONE",
            current_stage_passed=self._pipeline.current_stage_passed,
        )
        self._session_snapshots.append(snapshot)

        # Return outcome with the updated pipeline
        outcome_obj = BenchmarkSessionOutcome(pipeline_record=[], pipeline_state=self._pipeline)
        return outcome_obj


@pytest.mark.asyncio
async def test_sequential_stage_advancement_one_stage_per_session(
    tmp_path: Path,
) -> None:
    """
    Test that in sequential mode, each session advances the pipeline by exactly one stage.
    
    This test reproduces the bug where the pipeline advances TWO stages after cargo_build,
    skipping the test_writing stage.
    
    Expected sequence:
      Session 0: read_code stage, record read_file, advance to cargo_build
      Session 1: cargo_build stage, record cargo_build, advance to test_writing
      Session 2: test_writing stage, no goal (NONE), stay at test_writing
      Session 3: cargo_test stage, record cargo_test, advance to aeneas_proof
    
    Actual (buggy) sequence:
      Session 0: read_code stage, record read_file, advance to cargo_build
      Session 1: cargo_build stage, record cargo_build, advance PAST test_writing to cargo_test
      (Session 2 is skipped; test_writing is never visited)
    """

    # Create benchmark configuration for sequential mode with rust_code_aeneas pipeline
    benchmark_configuration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.RUST_CODE_AENEAS
    _prepare_workspace(benchmark_configuration, tmp_path)

    # Set up controller with fake model manager
    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _SimpleFakeModelManager(  # type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )

    # Track sessions and stage snapshots
    session_snapshots: list[StageSnapshot] = []
    session_count = 0
    max_sessions = 10  # Increase limit since we may go out of bounds

    # Mock run_benchmark_session to create session doubles that record goal tools
    original_run_benchmark_session = None

    async def mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        nonlocal session_count
        
        pipeline = kwargs.get("pipeline_state")
        if not pipeline:
            return BenchmarkSessionOutcome(pipeline_record=[])

        # Stop if we've reached the end of the pipeline
        current_index = pipeline.get_current_step_index()
        total_steps = pipeline.get_total_steps()
        if current_index >= total_steps:
            return BenchmarkSessionOutcome(pipeline_record=[], pipeline_state=pipeline)

        # Stop after max_sessions to prevent infinite loops
        if session_count >= max_sessions:
            return BenchmarkSessionOutcome(pipeline_record=[], pipeline_state=pipeline)

        session_double = _GoalToolSessionDouble(
            pipeline=pipeline,
            session_index=session_count,
            session_snapshots=session_snapshots,
        )
        session_count += 1
        return await session_double.simulate_session()

    # Patch the run_benchmark_session function BEFORE calling start_with_configuration
    import src.benchmark.orchestration.benchmark_controller

    original_run_benchmark_session = src.benchmark.orchestration.benchmark_controller.run_benchmark_session
    src.benchmark.orchestration.benchmark_controller.run_benchmark_session = mock_run_benchmark_session

    try:
        # Start the benchmark and wait for completion (this will use the mocked session)
        view = await controller.start_with_configuration(config=benchmark_configuration)
        await view.wait()
    except IndexError as e:
        # Capture the error if the pipeline goes out of bounds - this indicates the bug
        error_msg = str(e)
        if "out of range" in error_msg and "7" in error_msg:
            # The pipeline advanced to index 7, but rust_code_aeneas only has 7 stages (0-6)
            # This indicates that it skipped a stage, confirming the bug
            pass  # We'll verify this in assertions below
        else:
            raise
    finally:
        # Restore the original function
        if original_run_benchmark_session:
            src.benchmark.orchestration.benchmark_controller.run_benchmark_session = (
                original_run_benchmark_session
            )

    # Verify the sequence of stages visited
    assert len(session_snapshots) >= 2, (
        f"Expected at least 2 sessions, got {len(session_snapshots)}"
    )

    # Expected stage progression
    expected_progression = [
        ("read_code", 0),
        ("cargo_build", 1),
        ("test_writing", 2),
        ("cargo_test", 3),
    ]

    # Build actual progression from snapshots (record where each session started)
    actual_progression = [
        (snapshot.stage_name, snapshot.step_index) for snapshot in session_snapshots
    ]

    # Print diagnostic info
    print("\n=== Sequential Stage Advancement Test ===")
    print(f"Expected progression: {expected_progression}")
    print(f"Actual progression: {actual_progression}")
    print("\nDetailed snapshots:")
    for snapshot in session_snapshots:
        print(
            f"  Session {snapshot.session_index}: "
            f"Stage={snapshot.stage_name} (index={snapshot.step_index}), "
            f"Goal={snapshot.goal_tool}, "
            f"Passed={snapshot.current_stage_passed}"
        )

    # PRIMARY ASSERTION: Verify test_writing stage is visited
    stage_names_visited = [snapshot.stage_name for snapshot in session_snapshots]
    
    # Build expected stage names from expected progression
    [stage_name for stage_name, _ in expected_progression[:len(actual_progression)]]
    
    # The bug: test_writing is skipped after cargo_build
    assert "test_writing" in stage_names_visited, (
        f"test_writing stage was NOT visited. "
        f"Expected progression: {expected_progression} "
        f"Actual progression: {actual_progression} "
        f"Stages visited: {stage_names_visited}. "
        f"This CONFIRMS THE BUG: pipeline skipped test_writing after cargo_build."
    )
