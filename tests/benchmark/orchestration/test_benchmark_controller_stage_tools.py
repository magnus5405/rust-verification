# mypy: disable-error-code="assignment,no-untyped-def"
from __future__ import annotations
from pathlib import Path
from typing import Any, Callable

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, PipelineType
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.models.model_interface import ModelSelectionOption
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration
from tests.benchmark.orchestration.benchmark_controller_helper import prepare_workspace


class _FakeClient:
    def __init__(self, model_name: str, models: list[str]) -> None:
        self.model_name = model_name
        self.models = [ModelSelectionOption(id=model_id, name=model_id) for model_id in models]

    async def list_models(self):
        return self.models


class _FakeModelManager:
    def __init__(self, available_clients: list[str], available_models: dict[str, list[str]]) -> None:
        self.available_clients = available_clients
        self.available_models = available_models

    def get_available_clients(self) -> list[str]:
        return self.available_clients

    def set_logger(self, logger: Callable[[str], None]) -> None:
        del logger
        pass

    def get_client(self, client_id: str):
        models = self.available_models.get(client_id, [])
        return _FakeClient(model_name=client_id, models=models)

    def set_pipeline(self, pipeline: Any) -> None:
        pass


@pytest.mark.asyncio
async def test_benchmark_controller_sequential_stage_tools_exact_match_with_overlap_and_goals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that in sequential benchmark mode, each stage gets exactly the globally allowed tools
    plus its stage-specific tools (including goal if not NONE), testing edge cases like:
    - Overlapping tools between stages
    - Stage goals that are not "NONE"
    """
    # Create a temporary pipeline with three stages, testing various edge cases
    pipeline_dir = tmp_path / "pipelines"
    pipeline_dir.mkdir()
    
    # Stage 1: has tools "tool_a", "tool_b"; goal "GOAL_A" (not NONE)
    # Stage 2: has tools "tool_b", "tool_c"; goal "NONE" 
    # Stage 3: has tools "tool_c", "tool_d"; goal "GOAL_C" (not NONE)
    # Note: tool_b appears in both stage 1 and stage 2 (overlap)
    # Note: tool_c appears in both stage 2 and stage 3 (overlap)
    pipeline_yaml = """
turn_type: sequential
steps:
  - stage_name: "Stage 1"
    goal: "GOAL_A"
    tools: ["tool_a", "tool_b"]
    skills: []
  - stage_name: "Stage 2"
    goal: "NONE"
    tools: ["tool_b", "tool_c"]
    skills: []
  - stage_name: "Stage 3"
    goal: "GOAL_C"
    tools: ["tool_c", "tool_d"]
    skills:
"""
    (pipeline_dir / f"{PipelineType.MOCK_PIPELINE.value}.yaml").write_text(pipeline_yaml.strip())
    
    # Monkeypatch the PIPELINE_DIR to use our temporary directory
    monkeypatch.setattr(
        "src.benchmark.pipeline.PIPELINE_DIR",
        pipeline_dir,
    )
    
    # Create benchmark configuration using our custom pipeline
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE
    prepare_workspace(benchmark_configuration, tmp_path)
    
    # Set up controller with fake model manager
    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager( #type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )
    
    # Expected global tools (from _method_tool_names when stage_index is not None)
    # These are the tools that should be available in EVERY stage
    global_tools = {"read_file",
                    "list_files",
                    "list_tasks",
                    "get_current_task_description",
                    "get_task_summary",
                    "task_handoff_summary",
                    "list_previous_task_summaries",
                    "advance_to_next_task",
                    "return_to_previous_task",}
    
    # Expected tools for each stage (global tools + stage-specific tools + goal if not NONE)
    expected_stage_0_tools = global_tools.union({"tool_a", "tool_b", "GOAL_A"})
    expected_stage_1_tools = global_tools.union({"tool_b", "tool_c"})  # Goal is NONE, so not added
    expected_stage_2_tools = global_tools.union({"tool_c", "tool_d", "GOAL_C"})
    
    # Mock run_benchmark_session to capture the tool_names argument
    captured_tool_names_per_call = []
    
    async def _mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        # Capture the tool_names argument
        tool_names = kwargs.get("tool_names", set())
        captured_tool_names_per_call.append(tool_names)
        # Mark the stage as passed so the controller advances to the next stage
        pipeline = kwargs.get("pipeline_state")
        if pipeline is not None:
            pipeline.current_stage_passed = True
        return BenchmarkSessionOutcome(pipeline_record=[], pipeline_state=pipeline)
    
    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _mock_run_benchmark_session,
    )
    
    # Start the benchmark and wait for completion
    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()
    
    # Verify that run_benchmark_session was called exactly three times (once per stage)
    assert len(captured_tool_names_per_call) == 3, f"Expected 3 calls, got {len(captured_tool_names_per_call)}"
    
    # Verify that each call received exactly the correct tool set (no more, no less)
    actual_stage_0_tools = captured_tool_names_per_call[0]
    actual_stage_1_tools = captured_tool_names_per_call[1]
    actual_stage_2_tools = captured_tool_names_per_call[2]
    
    assert actual_stage_0_tools == expected_stage_0_tools, \
        f"Stage 0 tools mismatch.\nExpected: {expected_stage_0_tools}\nActual: {actual_stage_0_tools}"
    assert actual_stage_1_tools == expected_stage_1_tools, \
        f"Stage 1 tools mismatch.\nExpected: {expected_stage_1_tools}\nActual: {actual_stage_1_tools}"
    assert actual_stage_2_tools == expected_stage_2_tools, \
        f"Stage 2 tools mismatch.\nExpected: {expected_stage_2_tools}\nActual: {actual_stage_2_tools}"
        
    # Additional verification: check that overlapping tools are handled correctly
    # tool_b should be in stage 0 and stage 1, but not stage 2
    assert "tool_b" in actual_stage_0_tools
    assert "tool_b" in actual_stage_1_tools
    assert "tool_b" not in actual_stage_2_tools
    
    # tool_c should be in stage 1 and stage 2, but not stage 0
    assert "tool_c" not in actual_stage_0_tools
    assert "tool_c" in actual_stage_1_tools
    assert "tool_c" in actual_stage_2_tools
    
    # Non-NONE goals should be included in their respective stages
    assert "GOAL_A" in actual_stage_0_tools
    assert "GOAL_A" not in actual_stage_1_tools
    assert "GOAL_A" not in actual_stage_2_tools
    
    assert "GOAL_C" not in actual_stage_0_tools
    assert "GOAL_C" not in actual_stage_1_tools
    assert "GOAL_C" in actual_stage_2_tools


@pytest.mark.asyncio
async def test_sequential_stage_session_gets_only_its_step_specific_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sequential mode should isolate step-specific task tools per stage session."""
    pipeline_dir = tmp_path / "pipelines"
    pipeline_dir.mkdir()

    pipeline_yaml = """
turn_type: sequential
steps:
  - stage_name: "Stage 1"
    goal: "NONE"
    tools: ["tool_a"]
    skills: []
  - stage_name: "Stage 2"
    goal: "NONE"
    tools: ["tool_b"]
    skills: []
  - stage_name: "Stage 3"
    goal: "NONE"
    tools: ["tool_c"]
    skills: []
"""
    (pipeline_dir / f"{PipelineType.MOCK_PIPELINE.value}.yaml").write_text(pipeline_yaml.strip())

    monkeypatch.setattr("src.benchmark.pipeline.PIPELINE_DIR", pipeline_dir)

    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE
    prepare_workspace(benchmark_configuration, tmp_path)

    recorded_tool_names: list[set[str]] = []

    async def _mock_run_benchmark_session(**kwargs: Any) -> BenchmarkSessionOutcome:
        tool_names = kwargs.get("tool_names", set())
        recorded_tool_names.append(set(tool_names))

        pipeline = kwargs.get("pipeline_state")
        if pipeline is not None:
            pipeline.current_stage_passed = True
        return BenchmarkSessionOutcome(pipeline_record=[], pipeline_state=pipeline)

    monkeypatch.setattr(
        "src.benchmark.orchestration.benchmark_controller.run_benchmark_session",
        _mock_run_benchmark_session,
    )

    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = _FakeModelManager(  # type: ignore[method-assign]
        available_clients=[SDKClientKind.COPILOT_CLIENT],
        available_models={SDKClientKind.COPILOT_CLIENT: ["fake-model"]},
    )

    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()

    assert len(recorded_tool_names) == 3, f"Expected 3 stage sessions, got {len(recorded_tool_names)}"

    stage_1_tools = recorded_tool_names[0]
    stage_2_tools = recorded_tool_names[1]
    stage_3_tools = recorded_tool_names[2]

    assert "tool_a" in stage_1_tools
    assert "tool_b" not in stage_1_tools
    assert "tool_c" not in stage_1_tools
    assert "tool_b" in stage_2_tools
    assert "tool_a" not in stage_2_tools
    assert "tool_c" not in stage_2_tools
    assert "tool_c" in stage_3_tools
    assert "tool_a" not in stage_3_tools
    assert "tool_b" not in stage_3_tools