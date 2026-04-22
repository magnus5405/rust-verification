"""Tests for the split report TUI."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.reporting.report import ReportResult
from src.tui.report.screen import format_batch_label, iter_report_result_messages


def test_format_batch_label_prefers_paths_relative_to_benchmarks_root(tmp_path: Path) -> None:
    benchmarks_root = tmp_path / "benchmarks"
    batch = benchmarks_root / "task_a" / "model_x"

    assert format_batch_label(batch, benchmarks_root) == "task_a/model_x"


def test_format_batch_label_falls_back_to_absolute_path(tmp_path: Path) -> None:
    benchmarks_root = tmp_path / "benchmarks"
    outside = tmp_path / "elsewhere" / "model_y"

    assert format_batch_label(outside, benchmarks_root) == str(outside)


def test_report_result_messages_include_warnings_and_outputs(tmp_path: Path) -> None:
    report_dir = tmp_path / "reports"
    output_file = report_dir / "summary.csv"
    output_file.parent.mkdir(parents=True)
    output_file.write_text("ok", encoding="utf-8")
    fake_result = ReportResult(output_paths=[output_file], warnings=["heads up"], ok=True)

    messages = iter_report_result_messages(fake_result)

    assert any("heads up" in line for line in messages)
    assert any("summary.csv" in line for line in messages)
    assert messages[-1] == "Done."
