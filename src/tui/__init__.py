"""Package exports for the Textual UI entrypoints."""

from __future__ import annotations

__all__ = ["BenchmarkApp", "ReportApp", "RootTuiApp", "SDKConfiguration"]


def __getattr__(name: str):
    if name == "RootTuiApp":
        from src.tui.app import RootTuiApp

        return RootTuiApp
    if name == "SDKConfiguration":
        from src.tui.config.screen import SDKConfiguration

        return SDKConfiguration
    if name == "BenchmarkApp":
        from src.tui.benchmark.screen import BenchmarkApp

        return BenchmarkApp
    if name == "ReportApp":
        from src.tui.report.screen import ReportApp

        return ReportApp
    raise AttributeError(name)
