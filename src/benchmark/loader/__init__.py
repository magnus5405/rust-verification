"""Benchmark dataset loaders."""

from src.benchmark.loader.predefined import (
    PredefinedTask,
    PredefinedTaskLoader,
    pipeline_mode_for_input,
    pipeline_mode_for_predefined,
)

__all__ = [
    "PredefinedTask",
    "PredefinedTaskLoader",
    "pipeline_mode_for_input",
    "pipeline_mode_for_predefined",
]
