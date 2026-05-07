"""Tests for top-level CLI argument parsing."""

from __future__ import annotations

from src.main import parse_args


def test_benchmark_run_max_retries_default() -> None:
    args = parse_args(["benchmark", "run", "--task", "prime"])

    assert args.max_retries == 3


def test_benchmark_run_max_retries_option_aliases() -> None:
    long_args = parse_args(
        ["benchmark", "run", "--task", "prime", "--max-retries", "4"]
    )
    short_args = parse_args(["benchmark", "run", "--task", "prime", "--retries", "2"])

    assert long_args.max_retries == 4
    assert short_args.max_retries == 2
