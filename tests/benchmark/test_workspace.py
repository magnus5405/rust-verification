"""Tests for benchmark workspace creation behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.workspace import BenchmarkWorkspace, benchmark_name_validation_error


def test_create_workspace_omits_hax_dependency_for_aeneas(tmp_path: Path) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = workspace_mgr.create("run_aeneas", verification_method="aeneas", overwrite=True)

    cargo_toml = (ws / "Cargo.toml").read_text(encoding="utf-8")
    assert "hax-lib" not in cargo_toml


def test_create_workspace_does_not_create_unused_directories(tmp_path: Path) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = workspace_mgr.create("run_minimal", overwrite=True)

    for dirname in ("src", "tests", "proofs", "results"):
        assert (ws / dirname).is_dir()

    for dirname in ("agent", "graphs", "specs"):
        assert not (ws / dirname).exists()


def test_create_workspace_adds_hax_dependency_for_hax(tmp_path: Path) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = workspace_mgr.create("run_hax", verification_method="hax", overwrite=True)

    cargo_toml = (ws / "Cargo.toml").read_text(encoding="utf-8")
    assert 'hax-lib = { git = "https://github.com/hacspec/hax", branch = "main" }' in cargo_toml


def test_benchmark_name_validation_rejects_leading_digit() -> None:
    assert (
        benchmark_name_validation_error("1233123")
        == "Benchmark name cannot start with a number."
    )


def test_benchmark_name_validation_rejects_special_characters() -> None:
    for name in ("bad.name", "bad name", "bad/name", "bad+name"):
        assert (
            benchmark_name_validation_error(name)
            == "Benchmark name can only contain letters, numbers, hyphens, or underscores."
        )


def test_create_workspace_rejects_invalid_name_before_creating_directories(tmp_path: Path) -> None:
    base_dir = tmp_path / "benchmarks"
    workspace_mgr = BenchmarkWorkspace(base_dir=base_dir)

    with pytest.raises(ValueError, match="cannot start with a number"):
        workspace_mgr.create("1233123")

    assert not base_dir.exists()
