from pathlib import Path

from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    WireApiKind,
)


def get_mock_benchmark_configuration(workspace: Path) -> BenchmarkConfiguration:
    model_configuration = ModelConfiguration(
        model_name="fake-model",
        provider=ProviderConfig(
            provider_id="fake_client",
            provider_kind=SDKProviderKind.COPILOT,
            wire_api=WireApiKind.COMPLETIONS,
            api_key=None,
            base_url=None,
        ),
        client_id="fake_client",
    )
    task_configuration = TaskConfiguration(
        task_id="increment",
        benchmark_name="mock_benchmark",
        task_type=PipelineType.MOCK_PIPELINE,
        turn_type=BenchmarkTurnType.CONTINUOUS,
        verification_method="hax",
    )

    return BenchmarkConfiguration(
        models=ModelProfile(
            profile_id="fake_client",
            main_model=model_configuration,
        ),
        task=task_configuration,
        workspace_root=workspace,
        max_retries=0,
    )
