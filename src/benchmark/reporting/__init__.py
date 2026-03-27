"""Benchmark result discovery, comparison tables, and plot generation.

Heavy dependencies (matplotlib, pandas) load only when using ``report`` or
``plots`` submodules. For discovery-only code use:

    from src.benchmark.reporting.loader import load_report_dataset
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.benchmark.reporting.report import ReportConfig, ReportResult

__all__ = ["ReportConfig", "ReportResult", "generate_report"]


def __getattr__(name: str) -> Any:
    if name in ("ReportConfig", "ReportResult", "generate_report"):
        from src.benchmark.reporting import report as _report

        return getattr(_report, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
