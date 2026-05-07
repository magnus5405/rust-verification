from __future__ import annotations
from pathlib import Path
from typing import Any

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, PipelineType
from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.models.model_interface import ModelSelectionOption, SDKClientKind
from src.models.tools import GLOBAL_ALLOWED_TOOLS
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


class _FakeClient:
    def __init__(self, model_name: str, models: list[str]) -> None:
        self.model_name = model_name
        self.models = [{"id": model_id, "name": model_id} for model_id in models]

    async def list_models(self):
        return self.models


class _AdvanceTrackingClient:
    def __init__(
        self,
        model_name: str,
        models: list[ModelSelectionOption],
        stage_tool_calls: list[list[str]],
    ) -> None:
        self.model_name = model_name
        self.models = models
        self.stage_tool_calls = stage_tool_calls
        self._session = None

        models[0] = ModelSelectionOption(
            id=model_name,
            name=model_name,
        )

    async def list_models(self):
        return self.models

    async def create_session(self, session_config):
        # Record which tools were made available for this session
        tool_names = [tool.name for tool in session_config.tools]
        self.stage_tool_calls.append(tool_names)
        
        # Create a mock session that will auto-advance on first call
        class _AdvancingSession:
            def __init__(self):
                self.call_count = 0
                
            async def send(self, payload):
                self.call_count += 1
                # On first call, simulate advancing to next task by calling the advance tool
                if self.call_count == 1 and self._advance_tool:
                    await self._advance_tool.callable(self._advance_tool.paramtypes())
                    
                # Always send idle event
                for handler in list(self._handlers):
                    handler(
                        {
                            "type": "SESSION_IDLE",
                            "data": {"background_tasks": {"agents": [], "shells": []}}
                        }
                    )
            
            def on(self, handler):
                self._handlers.append(handler)
                return lambda: self._handlers.remove(handler) if handler in self._handlers else None
                
            # Find the advance_to_next_task tool in the session config
            @property
            def _advance_tool(self):
                for tool in session_config.tools:
                    if tool.name == "advance_to_next_task":
                        return tool
                return None
                
            _handlers = []
        
        session = _AdvancingSession()
        self._session = session
        return session

    async def stop_session(self):
        return None


class _StageTrackingModelManager:
    def __init__(self, client):
        self._logger = lambda _x: None
        self._clients = {SDKClientKind.COPILOT_CLIENT: client}
        self._session = None
        self._active_client_id = None
        self._active_workspace = None
        # We'll mock the permission handler when needed

    def get_available_clients(self):
        return list(self._clients.keys()) + [SDKClientKind.COPILOT_CLIENT]

    def get_client(self, client_id):
        return self._clients.get(client_id)

    def set_pipeline(self, pipeline):
        # Mock the permission handler creation
        pass

    def get_permission_handler(self):
        # Return a mock permission handler
        class MockHandler:
            def request(self, *args, **kwargs):
                return True
        return MockHandler()



@pytest.mark.asyncio
async def test_benchmark_controller_sequential_stage_tools_exact_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that in sequential benchmark mode, each stage gets exactly the globally allowed tools
    plus its stage-specific tools (including goal if not NONE)."""
    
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
    (pipeline_dir / "mock_pipeline.yaml").write_text(pipeline_yaml.strip())
    
    monkeypatch.setattr(
        "src.benchmark.pipeline.PIPELINE_DIR",
        pipeline_dir,
    )

    
    # Create benchmark configuration using our custom pipeline
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE  # Match the filename without .yaml
    
    # Track tool calls per stage
    stage_tool_calls: list[list[str]] = []
    
    # Set up client and model manager
    client = _AdvanceTrackingClient(
        model_name="fake-model",
        models=[ModelSelectionOption(id="test-model", name="test-model")],
        stage_tool_calls=stage_tool_calls,
    )
    model_manager = _StageTrackingModelManager(client)
    
    # Set up controller
    controller = BenchmarkController(callback=lambda x: print(x))
    controller._model_manager = model_manager  # type: ignore[assignment]
    
    # Initialize controller state (loads pipeline, sets up tools)
    await controller.start_with_configuration(config=benchmark_configuration)
    

    # Monkeypatch the global allowed tools to a known set for testing
    monkeypatch.setattr(
        "src.models.tools.GLOBAL_ALLOWED_TOOLS", {"read_file", "list_files", "list_tasks", "get_current_task_description"}
    )
    
    # Expected tools for each stage (global tools + stage-specific tools + goal if not NONE)
    expected_stage_0_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_a", "tool_b", "GOAL_A"})
    expected_stage_1_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_b", "tool_c"})  # Goal is NONE, so not added
    expected_stage_2_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_c", "tool_d", "GOAL_C"})
    
    # Start the benchmark and wait for completion
    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()
    
    # Verify that we got exactly 3 tool call recordings (one per stage)
    assert len(stage_tool_calls) == 3, f"Expected 3 stage tool calls, got {len(stage_tool_calls)}"
    
    # Convert to sets for comparison
    actual_stage_0_tools = set(stage_tool_calls[0])
    actual_stage_1_tools = set(stage_tool_calls[1])
    actual_stage_2_tools = set(stage_tool_calls[2])
    
    # Verify that each stage got exactly the correct tool set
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

