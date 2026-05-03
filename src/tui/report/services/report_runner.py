"""Report generation helpers for the report TUI."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from src.benchmark.reporting.report import ReportConfig, ReportResult, generate_report
from src.benchmark.workspace import BENCHMARKS_ROOT


def normalize_output_dir(raw_value: str, repo_root: Path) -> Path:
    output_dir = Path(raw_value.strip())
    if output_dir.is_absolute():
        return output_dir
    return repo_root / output_dir


def build_report_config(
    *,
    inputs: list[Path],
    output_dir: Path,
    task_filters: list[str] | None,
    model_filters: list[str] | None,
    progress: Callable[[str], None] | None,
) -> ReportConfig:
    return ReportConfig(
        input_paths=inputs or [BENCHMARKS_ROOT],
        output_dir=output_dir,
        task_filters=task_filters,
        model_filters=model_filters,
        formats="png",
        progress=progress,
    )


def run_report(config: ReportConfig) -> ReportResult:
    return generate_report(config)
