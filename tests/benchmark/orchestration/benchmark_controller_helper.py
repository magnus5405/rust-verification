from pathlib import Path

from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration, BenchmarkTurnType, ModelConfiguration, PipelineType, TaskConfiguration
from src.tui.models import ResolvedProviderConfig


def get_mock_benchmark_configuration(workspace: Path) -> BenchmarkConfiguration:
    model_configuration = ModelConfiguration(
        model_name="fake-model",
        provider=ResolvedProviderConfig(provider_id="fake_client", type="fake_client"),
        client_id="fake_client",
    )
    task_configuration = TaskConfiguration(
        benchmark_name="mock_benchmark",
        task_type=PipelineType.MOCK_PIPELINE,
        turn_type=BenchmarkTurnType.CONTINUOUS,
        verification_method="hax",
    )

    return BenchmarkConfiguration(
        model=model_configuration,
        subagent=None,
        task=task_configuration,
        workspace_root=workspace,
        max_retries=3
    )
