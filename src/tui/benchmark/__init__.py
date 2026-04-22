"""Benchmark TUI package."""

from __future__ import annotations

__all__ = ["BenchmarkApp"]


def __getattr__(name: str):
    if name == "BenchmarkApp":
        from src.tui.benchmark.screen import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(name)
