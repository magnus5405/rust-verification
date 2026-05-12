from pathlib import Path
import shutil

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
from src.utils.client_id import SDKClientKind
from src.benchmark.types import BenchmarkConfig
from src.benchmark.workspace import BenchmarkWorkspace


def get_mock_benchmark_configuration(workspace: Path) -> BenchmarkConfiguration:
    model_configuration = ModelConfiguration(
        model_name="fake-model",
        provider=ProviderConfig(
            provider_id="copilot",
            provider_kind=SDKProviderKind.COPILOT,
            wire_api=WireApiKind.COMPLETIONS,
            api_key=None,
            base_url=None,
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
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


def prepare_workspace(config: BenchmarkConfiguration, tmp_path: Path) -> Path:
    manager = BenchmarkWorkspace(base_dir=tmp_path / "workspace")
    workspace = manager.create(
        config.task.benchmark_name,
        input_type=getattr(config.task, "input_type", "rust_code"),
        verification_method=config.task.verification_method,
        overwrite=True,
    )
    (workspace / "metrics").mkdir(parents=True, exist_ok=True)
    config.task.prepared_workspace = workspace

    cfg = BenchmarkConfig(
        name=config.task.benchmark_name,
        input_type=getattr(config.task, "input_type", "rust_code"),
        verification_method=config.task.verification_method,
        task_id=config.task.task_id,
    )
    BenchmarkWorkspace.write_config(workspace, cfg)

    pipeline_src = Path(__file__).resolve().parents[3] / "src" / "benchmark" / "pipelines" / "mock_pipeline.yaml"
    pipeline_dst = workspace / "mock_pipeline.yaml"
    if pipeline_src.exists():
        shutil.copyfile(pipeline_src, pipeline_dst)
    return workspace
