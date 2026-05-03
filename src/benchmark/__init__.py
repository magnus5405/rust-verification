"""Benchmark task definitions, runner, TUI, and workspace management."""
from typing import Any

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


def __getattr__(name: str) -> Any:
    if name == "BenchmarkApp":
        from src.tui.benchmark.screen import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(name)
