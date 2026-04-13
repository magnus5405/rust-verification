"""Benchmark task definitions, runner, TUI, and workspace management."""
from src.benchmark.types import (  # noqa: F401
    BenchmarkConfig,
    ValidationResult,
    ValidationStatus,
)
from src.benchmark.workspace import BenchmarkWorkspace  # noqa: F401

__all__ = [
    "BenchmarkConfig",
    "BenchmarkWorkspace",
    "ValidationResult",
    "ValidationStatus",
    "BenchmarkApp",
]


def __getattr__(name: str):
    if name == "BenchmarkApp":
        from src.tui.benchmark_interface import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(name)
