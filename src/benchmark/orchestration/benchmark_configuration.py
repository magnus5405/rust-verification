



from pathlib import Path
from typing import Optional

from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionBridge
from src.benchmark.workspace import validate_benchmark_name
from src.models.config.config import ModelProfile, ModelProfileId, SettingsManager


class BenchmarkConfigurationFactory:
    @classmethod
    def build_configuration(
        cls,
        profile_id: str,
        benchmark_name: str,
        pipeline_mode: str,
        verification_method: str,
        workspace_root: Path,
        turn_type: BenchmarkTurnType,
        task_id: str,
        input_type: str = "rust_code",
        input_text: str = "",
        prepared_workspace: Path | None = None,
        repeat_index: int | None = None,
        stream_bridge: BenchmarkSessionBridge | None = None,
        max_retries: int = 1,
    ) -> BenchmarkConfiguration:
        """Build a benchmark configuration from the selected runtime provider profile."""

        validate_benchmark_name(benchmark_name)
        model_profile = cls._resolve_profile_model_config(profile_id)
        if model_profile is None:
            raise ValueError(f"Model profile with ID '{profile_id}' not found in settings.")
        
        return BenchmarkConfiguration(
            models=model_profile,
            task=TaskConfiguration(
                benchmark_name=benchmark_name,
                task_type=PipelineType(pipeline_mode),
                turn_type=turn_type,
                verification_method=verification_method,
                task_id=task_id,
                input_type=input_type,
                input_text=input_text,
                prepared_workspace=prepared_workspace,
                repeat_index=repeat_index,
            ),
            max_retries=max_retries,
            workspace_root=workspace_root,
            profile_id=profile_id,
            stream_bridge=stream_bridge,
        )
    
    @classmethod
    def _resolve_profile_model_config(
        cls,
        profile_id: ModelProfileId,
    ) -> Optional[ModelProfile]:
        """Resolve main and optional subagent model configs for a provider profile."""

        saved_model_profiles = SettingsManager.ensure_model_profiles()

        resolved = None

        for profile in saved_model_profiles:
            if profile.profile_id == profile_id:
                resolved = profile
                break

        return resolved
