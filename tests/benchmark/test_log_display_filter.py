"""Tests for benchmark log live-display filtering."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.log_display_filter import should_hide_benchmark_log_line_from_display


def test_should_hide_session() -> None:
    assert should_hide_benchmark_log_line_from_display("[session] foo") is True
    assert should_hide_benchmark_log_line_from_display("  [session] x") is True
    assert should_hide_benchmark_log_line_from_display("cargo build") is False


def test_read_last_log_lines_for_display_skips_session(tmp_path: Path) -> None:
    from src.benchmark.cli_pretty import read_last_log_lines_for_display, read_last_log_lines

    p = tmp_path / "b.log"
    p.write_text(
        "[session] a\n"
        "line one\n"
        "[session] b\n"
        "line two\n"
        "line three\n",
        encoding="utf-8",
    )
    assert read_last_log_lines(p, 3) == ["[session] b", "line two", "line three"]
    assert read_last_log_lines_for_display(p, 3) == ["line one", "line two", "line three"]


def test_read_last_log_lines_for_display_only_session(tmp_path: Path) -> None:
    from src.benchmark.cli_pretty import read_last_log_lines_for_display

    p = tmp_path / "s.log"
    p.write_text("[session] x\n[session] y\n", encoding="utf-8")
    assert read_last_log_lines_for_display(p, 3) == []
