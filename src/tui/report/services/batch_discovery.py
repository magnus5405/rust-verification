"""Report batch discovery helpers."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.discovery import discover_aggregate_batch_dirs
from src.benchmark.workspace import BENCHMARKS_ROOT


def discover_batch_dirs() -> list[Path]:
    """Discover benchmark batch directories under the default benchmarks root."""

    return discover_aggregate_batch_dirs(BENCHMARKS_ROOT)
