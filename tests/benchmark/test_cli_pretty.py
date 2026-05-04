"""Unit tests for benchmark CLI pretty-print helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.cli_pretty import (
    format_banner,
    format_run_detail_lines,
    format_reasoning_label,
    read_last_log_lines,
    run_passed,
)


def test_format_banner_one_model() -> None:
    s = format_banner("increment", ["gpt-5"], 3)
    assert "`gpt-5`" in s
    assert "3 times each" in s
    assert "`increment`" in s


def test_format_banner_two_models() -> None:
    s = format_banner("t", ["a", "b"], 2)
    assert "`a` and `b`" in s
    assert "2 times each" in s


def test_format_banner_three_models_oxford_comma() -> None:
    s = format_banner("task", ["x", "y", "z"], 3)
    assert "`x`, `y`, and `z`" in s
    assert "3 times each" in s


def test_run_passed_session_error_false() -> None:
    assert run_passed({"lean": {"lean_valid": True}}, "oops") is False


def test_run_passed_lean_valid() -> None:
    assert run_passed({"lean": {"lean_valid": True}}, None) is True
    assert run_passed({"lean": {"lean_valid": False}}, None) is False


def test_run_passed_fallback_lake_without_lean_key() -> None:
    assert run_passed({"pipeline": {"lake_passed": True}}, None) is True
    assert run_passed({"pipeline": {"lake_passed": False}}, None) is False


def test_run_passed_no_metrics() -> None:
    assert run_passed(None, None) is False


def test_format_reasoning_label() -> None:
    assert format_reasoning_label("high") == "high"
    assert format_reasoning_label(None) == "none"
    assert format_reasoning_label("") == "none"


def test_format_run_detail_lines_full_metrics() -> None:
    metrics = {
        "pipeline": {
            "build_passed": True,
            "hax_passed": True,
            "lake_passed": True,
        },
        "tests": {
            "snapshot": {
                "unit_pass": 3,
                "unit_total": 3,
                "prop_pass": 2,
                "prop_total": 2,
            }
        },
        "coverage": {"coverage_line_pct": 82.0},
        "lean": {"lean_valid": True, "lean_attempts": 2},
        "scoring": {"score": 0.21},
    }
    lines = format_run_detail_lines(metrics)
    assert any("Cargo build: passed" in ln for ln in lines)
    assert any("Unit tests: 3/3 passed" in ln for ln in lines)
    assert any("Property tests: 2/2 passed" in ln for ln in lines)
    assert any("82%" in ln for ln in lines)
    assert any("Lean proof: valid (2 attempts)" in ln for ln in lines)
    assert any(ln.startswith("Score 0.21") for ln in lines)


def test_format_run_detail_lines_coverage_error() -> None:
    metrics = {
        "pipeline": {"build_passed": True, "hax_passed": True, "lake_passed": False},
        "tests": {"snapshot": {"unit_pass": 1, "unit_total": 1, "prop_pass": 1, "prop_total": 1}},
        "coverage": {"coverage_error": "error: no such command: `llvm-cov`"},
        "lean": {"lean_valid": False, "lean_attempts": 1},
        "scoring": {"score": 0.0},
    }
    lines = format_run_detail_lines(metrics)
    assert any("llvm-cov" in ln or "unavailable" in ln for ln in lines)
    assert any("Lean proof: failed (1 attempts)" in ln for ln in lines)


def test_read_last_log_lines_tail(tmp_path: Path) -> None:
    p = tmp_path / "bench.log"
    p.write_text("alpha\nbeta\ngamma\ndelta\n", encoding="utf-8")
    assert read_last_log_lines(p, 3) == ["beta", "gamma", "delta"]


def test_read_last_log_lines_fewer_than_n(tmp_path: Path) -> None:
    p = tmp_path / "a.log"
    p.write_text("only\n", encoding="utf-8")
    assert read_last_log_lines(p, 3) == ["only"]


def test_read_last_log_lines_missing() -> None:
    assert read_last_log_lines(Path("/nonexistent/nope.log")) == []


def test_line_fixed_width_no_wrap() -> None:
    from src.benchmark.cli_pretty import _line_fixed_width

    assert len(_line_fixed_width("hi", 10)) == 10
    assert _line_fixed_width("hi", 10) == "hi        "
    long_txt = "x" * 100
    assert len(_line_fixed_width(long_txt, 12)) == 12


@pytest.mark.asyncio
async def test_spinner_non_tty_awaits_directly() -> None:
    from src.benchmark.cli_pretty import run_with_braille_spinner

    async def coro() -> int:
        return 42

    r = await run_with_braille_spinner(coro(), is_tty=False)
    assert r == 42


@pytest.mark.asyncio
async def test_spinner_non_tty_skips_log_tail(tmp_path: Path) -> None:
    from src.benchmark.cli_pretty import run_with_braille_spinner

    log = tmp_path / "benchmark.log"
    log.write_text("x\n", encoding="utf-8")

    async def coro() -> int:
        return 7

    r = await run_with_braille_spinner(coro(), is_tty=False, log_path=log)
    assert r == 7
