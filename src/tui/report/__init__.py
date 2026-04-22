"""Report TUI package."""

from __future__ import annotations

__all__ = ["ReportApp"]


def __getattr__(name: str):
    if name == "ReportApp":
        from src.tui.report.screen import ReportApp

        return ReportApp
    raise AttributeError(name)
