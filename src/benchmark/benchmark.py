"""Compatibility exports for the benchmark TUI.

The maintained implementation lives in ``src.tui.benchmark_interface``.
This module keeps the historic import path stable for tests and callers.
"""

from src.tui.benchmark_interface import BenchmarkApp

__all__ = ["BenchmarkApp"]
