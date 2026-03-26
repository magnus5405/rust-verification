"""Tests for benchmark aggregate.json discovery (pruned walk)."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.discovery import (
    DEFAULT_MAX_SCAN_DEPTH,
    discover_aggregate_batch_dirs,
    discover_metrics_json_paths,
)


def test_discover_finds_task_model_aggregate(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    batch = bench / "my_task" / "my_model"
    batch.mkdir(parents=True)
    (batch / "aggregate.json").write_text("{}", encoding="utf-8")

    found = discover_aggregate_batch_dirs(bench)
    assert found == [batch.resolve()]


def test_discover_skips_target_and_git(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    good = bench / "t" / "m"
    good.mkdir(parents=True)
    (good / "aggregate.json").write_text("{}", encoding="utf-8")

    # Should be ignored (under target/)
    junk = bench / "t" / "target" / "debug"
    junk.mkdir(parents=True)
    (junk / "aggregate.json").write_text("{}", encoding="utf-8")

    # Should be ignored (under .git/)
    git_fake = bench / "t" / ".git" / "objects"
    git_fake.mkdir(parents=True)
    (git_fake / "aggregate.json").write_text("{}", encoding="utf-8")

    found = discover_aggregate_batch_dirs(bench)
    assert found == [good.resolve()]


def test_discover_skips_results_subtree(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    batch = bench / "task" / "model"
    batch.mkdir(parents=True)
    (batch / "aggregate.json").write_text("{}", encoding="utf-8")
    run_results = batch / "run_1" / "results"
    run_results.mkdir(parents=True)
    (run_results / "aggregate.json").write_text("{}", encoding="utf-8")

    found = discover_aggregate_batch_dirs(bench)
    assert found == [batch.resolve()]


def test_max_depth_stops_deep_trees(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    parts = [bench]
    for i in range(DEFAULT_MAX_SCAN_DEPTH + 3):
        parts.append(parts[-1] / f"seg{i}")
    parts[-1].mkdir(parents=True)
    (parts[-1] / "aggregate.json").write_text("{}", encoding="utf-8")

    found = discover_aggregate_batch_dirs(bench, max_depth=DEFAULT_MAX_SCAN_DEPTH)
    assert found == []


def test_discover_metrics_json_under_run_results(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    ws = bench / "task" / "model" / "run_001"
    (ws / "results").mkdir(parents=True)
    metrics = ws / "results" / "metrics.json"
    metrics.write_text("{}", encoding="utf-8")

    paths = discover_metrics_json_paths(bench)
    assert paths == [metrics.resolve()]


def test_discover_metrics_skips_target_tree(tmp_path: Path) -> None:
    bench = tmp_path / "benchmarks"
    good = bench / "t" / "run_001"
    (good / "results").mkdir(parents=True)
    m_good = good / "results" / "metrics.json"
    m_good.write_text("{}", encoding="utf-8")

    bad = bench / "t" / "target" / "debug" / "run_001"
    (bad / "results").mkdir(parents=True)
    (bad / "results" / "metrics.json").write_text("{}", encoding="utf-8")

    paths = discover_metrics_json_paths(bench)
    assert paths == [m_good.resolve()]
