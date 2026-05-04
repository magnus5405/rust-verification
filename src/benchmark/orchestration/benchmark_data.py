from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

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


@dataclass
class TaskConfiguration:
    benchmark_name: str
    task_type: PipelineType
    turn_type: BenchmarkTurnType
    benchmark_source: Path


@dataclass
class BenchmarkConfiguration:
    model: ModelConfiguration
    subagent: Optional[ModelConfiguration]
    task: TaskConfiguration
    benchmark_root: Path
