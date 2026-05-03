from pathlib import Path

from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, ModelConfiguration, PipelineType, TaskConfiguration
from src.tui.models import ResolvedProviderConfig


def get_mock_benchmark_configuration(workspace: Path) -> BenchmarkConfiguration:
    model_configuration = ModelConfiguration(model_name = "mock", provider = ResolvedProviderConfig(provider_id = "mock_provider", type="mock_type"))
    task_configuration = TaskConfiguration(
            benchmark_name = "mock_benchmark",
            task_type = PipelineType.MOCK_PIPELINE,
            turn_type = BenchmarkTurnType.CONTINUOUS,
            benchmark_source = Path("/") ,
    )

    return BenchmarkConfiguration(
            model = model_configuration,
            task = task_configuration,
            benchmark_root = workspace,
    )