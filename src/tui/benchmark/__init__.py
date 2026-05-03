"""Benchmark TUI package."""

from __future__ import annotations

from typing import Any

__all__ = ["BenchmarkApp"]


def __getattr__(name: str) -> Any:
    if name == "BenchmarkApp":
        from src.tui.benchmark.screen import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(name)
