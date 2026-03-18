"""Benchmark task definitions, runner, TUI, and workspace management."""

from src.benchmark.runner import TaskRunner, load_task_from_json  # noqa: F401
from src.benchmark.types import (  # noqa: F401
    BenchmarkConfig,
    BenchmarkRunResult,
    BenchmarkTask,
    Difficulty,
    GenerationArtifacts,
    ValidationResult,
    ValidationStatus,
    VerinaEntry,
)
from src.benchmark.workspace import BenchmarkWorkspace  # noqa: F401
from src.benchmark.loader.verina import VerinaLoader  # noqa: F401

__all__ = [
    "BenchmarkConfig",
    "BenchmarkRunResult",
    "BenchmarkTask",
    "BenchmarkWorkspace",
    "Difficulty",
    "GenerationArtifacts",
    "TaskRunner",
    "ValidationResult",
    "ValidationStatus",
    "VerinaEntry",
    "VerinaLoader",
    "BenchmarkApp",
    "load_task_from_json",
]


def __getattr__(name: str):
    if name == "BenchmarkApp":
        from src.tui.benchmark_interface import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(name)
