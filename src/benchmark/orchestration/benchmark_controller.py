from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType
from typing import Callable

from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.pipeline import Pipeline
from src.models.model_interface import SDKClient
from src.models.model_manager import ModelManager
from src.models.tools import ToolRuntime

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
    _modelManager: ModelManager
    _pipeline: Pipeline
    _runtime: ToolRuntime
    _callback: Callable[[str], None]
    _available_clients: list[SDKClient]
    _available_models: list[str]

    def __init__(self, callback: Callable[[str], None]):
        self.callback = callback


    def start_with_configuration(self, config: BenchmarkConfiguration) -> BenchmarkView:
        #TODO: Add specific objects for managing the log output from 
        # each of the benchmark-related classes (such as a model-manager log handler)
        self._modelManager = ModelManager( lambda _msg: None )

        pipeline_type = config.task.task_type
        continuous_or_sequential = config.task.turn_type

        benchmark_name = config.task.benchmark_name

        benchmark_dir = config.benchmark_root / benchmark_name
        benchmark_dir.mkdir(parents=True, exist_ok=True)

        self._pipeline = Pipeline.load(pipeline_type.value, workspace_root=benchmark_dir, turn_type = continuous_or_sequential)

        self._runtime = ToolRuntime(workspace=benchmark_dir,
                                   logger=lambda _msg: None,
                                   pipeline=self._pipeline,
                                   specialist_runner=None,
                                   metrics=None,
                                   on_output=None)

        self._modelManager.set_pipeline(self._pipeline)

        self._modelManager.create_workspace(str(benchmark_dir), overwrite=True)

        

        return BenchmarkView()
        
    

    def register_callback(self, callback: Callable[[str], None]) -> None:
        raise NotImplementedError("Callback registration not implemented yet.")
    


