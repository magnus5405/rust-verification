"""Tests for benchmark workspace creation behavior."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.workspace import BenchmarkWorkspace


def test_create_workspace_omits_hax_dependency_for_aeneas(tmp_path: Path) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = workspace_mgr.create("run_aeneas", verification_method="aeneas", overwrite=True)

    cargo_toml = (ws / "Cargo.toml").read_text(encoding="utf-8")
    assert "hax-lib" not in cargo_toml


def test_create_workspace_adds_hax_dependency_for_hax(tmp_path: Path) -> None:
    workspace_mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = workspace_mgr.create("run_hax", verification_method="hax", overwrite=True)

    cargo_toml = (ws / "Cargo.toml").read_text(encoding="utf-8")
    assert 'hax-lib = { git = "https://github.com/hacspec/hax", branch = "main" }' in cargo_toml
