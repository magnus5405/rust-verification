from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from src.tui.models import ResolvedProviderConfig


# Enum to determine whether the benchmark is continuous or sequential
class BenchmarkTurnType(Enum):
    CONTINUOUS = "continuous"
    SEQUENTIAL = "sequential"


class PipelineType(Enum):
    MOCK_PIPELINE = "mock_pipeline"
    RUST_CODE_AENEAS = "rust_code_aeneas"
    NATURAL_LANGUAGE_AENEAS = "natural_language_aeneas"
    RUST_CODE_HAX = "rust_code_hax"
    NATURAL_LANGUAGE_HAX = "natural_language_hax"


@dataclass
class ModelConfiguration:
    model_name: str
    provider: ResolvedProviderConfig
    profile_id: str | None = None
    client_id: str = "copilot"
    provider_config: dict[str, Any] | None = None
    reasoning_effort: str | None = None
    model_capabilities: Any | None = None

    def __post_init__(self) -> None:
        if self.profile_id is None:
            self.profile_id = self.provider.provider_id
        if not self.client_id:
            self.client_id = "copilot"


@dataclass
class TaskConfiguration:
    benchmark_name: str
    task_type: PipelineType
    turn_type: BenchmarkTurnType
    verification_method: str = "aeneas"
    task_id: str | None = None
    input_type: str = "rust_code"
    input_text: str = ""
    prepared_workspace: Path | None = None
    repeat_index: int | None = None


@dataclass
class BenchmarkConfiguration:
    model: ModelConfiguration
    subagent: Optional[ModelConfiguration]
    task: TaskConfiguration
    max_retries: int
    workspace_root: Path
    profile_id: str | None = None
    stream_bridge: Any | None = None
    live_output: bool = True
    completion_sound: bool = True
