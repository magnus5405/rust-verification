# mypy: disable-error-code="assignment,no-untyped-call,no-untyped-def,var-annotated"
from __future__ import annotations
from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, PipelineType
from src.models.model_interface import ModelSelectionOption, SDKSessionEvent, SDKSessionEventType, SessionConfiguration
from src.models.model_manager import ModelManager
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


def _prepare_workspace(config: BenchmarkConfiguration, tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace" / config.task.benchmark_name
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    config.task.prepared_workspace = workspace
    return workspace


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
                # Mark the current stage as passed; the controller advances between sessions.
                if self.call_count == 1 and self._pipeline is not None:
                    self._pipeline.current_stage_passed = True
                    
                # Always send idle event
                for handler in list(self._handlers):
                    handler(
                        SDKSessionEvent(
                            type=SDKSessionEventType.SESSION_IDLE,
                            data=type(
                                "IdleData",
                                (),
                                {
                                    "background_tasks": type(
                                        "BackgroundTasks",
                                        (),
                                        {"agents": [], "shells": []},
                                    )()
                                },
                            )(),
                        )
                    )
            
            def on(self, handler):
                self._handlers.append(handler)
                return lambda: self._handlers.remove(handler) if handler in self._handlers else None
                
            @property
            def _pipeline(self):
                first_tool = next(iter(session_config.tools), None)
                return first_tool.runtime.pipeline if first_tool is not None else None
                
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
    
    pipeline_dir = tmp_path / "pipelines"
    pipeline_dir.mkdir()
    pipeline_yaml = """
turn_type: sequential
steps:
  - stage_name: "Stage 1"
    goal: "write_file"
    tools: ["write_file"]
    skills: []
  - stage_name: "Stage 2"
    goal: "NONE"
    tools: ["cargo_build"]
    skills: []
  - stage_name: "Stage 3"
    goal: "cargo_test"
    tools: ["cargo_test"]
    skills: []
"""
    (pipeline_dir / f"{PipelineType.MOCK_PIPELINE.value}.yaml").write_text(
        pipeline_yaml.strip(),
        encoding="utf-8",
    )
    monkeypatch.setattr("src.benchmark.pipeline.PIPELINE_DIR", pipeline_dir)

    # Create benchmark configuration using our custom pipeline
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path / "workspace")
    benchmark_configuration.task.turn_type = BenchmarkTurnType.SEQUENTIAL
    benchmark_configuration.task.task_type = PipelineType.MOCK_PIPELINE  # Match the filename without .yaml
    _prepare_workspace(benchmark_configuration, tmp_path)
    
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
    
    # Expected tools for each stage (sequential helper tools + stage-specific tools + goal if not NONE)
    sequential_tools = {
        "read_file",
        "list_files",
        "list_tasks",
        "get_current_task_description",
        "get_task_summary",
        "task_handoff_summary",
        "list_previous_task_summaries",
    }
    expected_stage_0_tools = sequential_tools.union({"write_file"})
    expected_stage_1_tools = sequential_tools.union({"cargo_build"})  # Goal is NONE.
    expected_stage_2_tools = sequential_tools.union({"cargo_test"})
    
    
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
        
    assert "write_file" in actual_stage_0_tools
    assert "write_file" not in actual_stage_1_tools
    assert "cargo_build" in actual_stage_1_tools
    assert "cargo_build" not in actual_stage_2_tools
    assert "cargo_test" in actual_stage_2_tools
    assert "cargo_test" not in actual_stage_0_tools

