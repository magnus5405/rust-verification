import asyncio

from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType
from typing import Callable

from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import ModelSelectionOption, SDKClient
from src.models.model_manager import ModelManager
from src.models.tools import ToolDef, ToolRuntime, initialize_tool_defs

"""
* TUI constructs a BenchmarkConfiguration
* TUI calls the initialized BenchmarkController with the BenchmarkConfiguration, using the start_with_configuration method
* BenchmarkController initializes the ModelManager, Pipeline, and ToolRuntime based on the BenchmarkConfiguration
* BenchmarkController provides a BenchmarkView to the TUI for displaying benchmark progress and results





Goals for BenchmarkController:
* Manage the lifecycle of the benchmark, including initialization, execution, and cleanup
* Provide an interface for the TUI/CLI to interact with the benchmark using the BenchmarkView to display progress and results
* Allow the caller to view information about running sessions, such as model output, tool execution
* Allow the caller to abort any running benchmark
"""


class BenchmarkController:
    _model_manager: ModelManager
    _pipeline: Pipeline
    _runtime: ToolRuntime
    _callback: Callable[[str], None]
    _available_tools: list[Callable[[ToolRuntime], ToolDef]]
    _initialized_tools: list[ToolDef]

    def __init__(self, callback: Callable[[str], None]) -> None:
        self._callback = callback
        

    def _boot_(self) -> None:
        # TODO: delegate processing the output from the model manager to a separate class
        self._model_manager_formatter: Callable[[str], None] = lambda x: None
        self._model_manager = ModelManager(self._model_manager_formatter)


    async def start_with_configuration(self, config: BenchmarkConfiguration) -> BenchmarkView:
        # Check whether the available client includes the model specified in the configuration
        available_clients = self._model_manager.get_available_clients()

        if config.model.provider.provider_id not in available_clients:
            raise RuntimeError(
                f"Client '{config.model.provider.provider_id}' specified in the configuration is not available. Available clients: {available_clients}"
            )

        client: SDKClient = self._model_manager.get_client(config.model.provider.provider_id)
        
        available_models: list[ModelSelectionOption] = await client.list_models()

        if config.model.model_name not in [model.id for model in available_models]:
            raise RuntimeError(
                f"Model '{config.model.model_name}' is not available for client '{config.model.provider.provider_id}'. Available models: {[model.id for model in available_models]}"
            )

        pipeline_type = config.task.task_type
        continuous_or_sequential = config.task.turn_type

        benchmark_name = config.task.benchmark_name

        benchmark_dir = config.workspace_root / benchmark_name
        benchmark_dir.mkdir(parents=True, exist_ok=True)

        view = BenchmarkView()

        self._pipeline = Pipeline.load(
            pipeline_type.value,
            workspace_root=benchmark_dir,
            turn_type=continuous_or_sequential,
        )

        self._runtime = ToolRuntime(
            workspace=benchmark_dir,
            logger=lambda _msg: None,
            pipeline=self._pipeline,
            on_output=view.add_log_entry,
        )

        self._model_manager.set_pipeline(self._pipeline)

        self._model_manager.create_workspace(str(benchmark_dir), overwrite=True)


        self._available_tools = initialize_tool_defs()



        try:
            if continuous_or_sequential == BenchmarkTurnType.CONTINUOUS:
                asyncio.create_task(self.run_continuous_benchmark(view))
            elif continuous_or_sequential == BenchmarkTurnType.SEQUENTIAL:
                asyncio.create_task(self.run_sequential_benchmark(view))
        except:
            pass
    

        return view


    #These functions should handle running the benchmark in either continuous or sequental mode
    #In sequential mode, the benchmark should check when a task is completed. Each time a task is started,
    # a new session should be started through the model manager. When the session is ended by the model move to the previous/next task depending on the final tool call
    def run_continuous_benchmark(self, view: BenchmarkView) -> None:
        raise NotImplementedError("Continuous benchmark execution is not yet implemented.")
        
    def run_sequential_benchmark(self, view: BenchmarkView) -> None:
        raise NotImplementedError("Sequential benchmark execution is not yet implemented.")
