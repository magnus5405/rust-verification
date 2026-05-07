from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    from src.models.config.config import ModelConfiguration, ModelProfile


# Enum to determine whether the benchmark is continuous or sequential
class BenchmarkTurnType(Enum):
    CONTINUOUS = "continuous"
    SEQUENTIAL = "sequential"


class PipelineType(Enum):
    MOCK_PIPELINE = "mock_pipeline"
    RUST_CODE_AENEAS = "rust_code_aeneas"
    CARGO_CRATE_AENEAS = "cargo_crate_aeneas"
    NATURAL_LANGUAGE_AENEAS = "natural_language_aeneas"
    RUST_CODE_HAX = "rust_code_hax"
    NATURAL_LANGUAGE_HAX = "natural_language_hax"


@dataclass
class TaskConfiguration:
    benchmark_name: str
    task_type: PipelineType
    turn_type: BenchmarkTurnType
    task_id: str
    verification_method: str = "aeneas"
    input_type: str = "rust_code"
    input_text: str = ""
    prepared_workspace: Path | None = None
    repeat_index: int | None = None


@dataclass
class BenchmarkConfiguration:
    models: ModelProfile
    task: TaskConfiguration
    max_retries: int
    workspace_root: Path
    profile_id: str | None = None
    stream_bridge: Any | None = None
    live_output: bool = True
    completion_sound: bool = True


__all__ = [
    "BenchmarkConfiguration",
    "BenchmarkTurnType",
    "ModelConfiguration",
    "PipelineType",
    "TaskConfiguration",
]
