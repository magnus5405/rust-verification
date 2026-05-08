from __future__ import annotations
from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, PipelineType
from src.models.model_interface import ModelSelectionOption, SessionConfiguration
from src.models.model_manager import ModelManager
from src.models.tools import GLOBAL_ALLOWED_TOOLS
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


class _AdvanceTrackingClient:
    def __init__(
        self,
        model_name: str,
        models: list[ModelSelectionOption],
        stage_tool_calls: list[list[str]],
    ) -> None:
        self.model_name = model_name
        self.models = models
        self.stage_tool_calls: list[list[str]] = stage_tool_calls
        self._session = None

        models[0] = ModelSelectionOption(
            id=model_name,
            name=model_name,
        )

    async def list_models(self):
        return self.models

    async def create_session(self, session_config:SessionConfiguration):
        # Record which tools were made available for this session
        tool_names: list[str] = [tool.name for tool in session_config.tools]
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
                raise RuntimeError("advance_to_next_task tool not found in session config")
                return None
                
            _handlers = []
        
        session = _AdvancingSession()
        self._session = session
        return session

    async def stop_session(self):
        return None


class _StageTrackingModelManager(ModelManager):
    def __init__(self, client):
        self._logger = lambda _x: None
        self._clients = {SDKClientKind.COPILOT_CLIENT: client}
        self._session = None
        self._active_client_id = None
        self._active_workspace = None
        self._permission_handler = None

    def get_available_clients(self):
        return list(self._clients.keys()) + [SDKClientKind.COPILOT_CLIENT]

    def get_client(self, client_id):
        return self._clients.get(client_id)
    
    def get_benchmark_logger(self):
        return lambda _x: None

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
    
    # Monkeypatch the global allowed tools to a known set for testing
    monkeypatch.setattr(
        "src.models.tools.GLOBAL_ALLOWED_TOOLS", {"read_file", "list_files", "list_tasks"}
    )
    

    # Create benchmark configuration using our custom pipeline
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path / "workspace")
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
    view = await controller.start_with_configuration(config=benchmark_configuration)
    await view.wait()
    
    # Expected tools for each stage (global tools + stage-specific tools + goal if not NONE)
    expected_stage_0_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_a", "tool_b", "GOAL_A"})
    expected_stage_1_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_b", "tool_c"})  # Goal is NONE, so not added
    expected_stage_2_tools = GLOBAL_ALLOWED_TOOLS.union({"tool_c", "tool_d", "GOAL_C"})
    
    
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

