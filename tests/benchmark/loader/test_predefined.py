"""Tests for predefined task loader."""

from __future__ import annotations
from pathlib import Path

import pytest

from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_input,
    pipeline_mode_for_predefined,
)
from src.benchmark.workspace import BenchmarkWorkspace


def test_list_tasks_contains_rust_addition_and_square() -> None:
    loader = PredefinedTaskLoader()
    tasks = loader.list_tasks()
    ids = [t.task_id for t in tasks]
    assert "nl_addition" in ids
    assert "nl_square" in ids
    assert "crate_sliding_window_stats" in ids
    assert "crate_vec_stack_queue" in ids


def test_resolve_sliding_window_stats_crate_task() -> None:
    loader = PredefinedTaskLoader()
    task = loader.resolve("crate_sliding_window_stats")
    assert task.input_type == "cargo_crate"
    assert task.category == "crates"
    assert task.crate_dir == "crate"
    assert pipeline_mode_for_predefined(task, "aeneas") == "cargo_crate_aeneas"


def test_resolve_vec_stack_queue_crate_task() -> None:
    loader = PredefinedTaskLoader()
    task = loader.resolve("crate_vec_stack_queue")
    assert task.input_type == "cargo_crate"
    assert task.category == "crates"
    assert task.crate_dir == "crate"
    assert task.difficulty == "easy"
    assert pipeline_mode_for_predefined(task, "aeneas") == "cargo_crate_aeneas"


def test_resolve_addition_rust_task() -> None:
    loader = PredefinedTaskLoader()
    t = loader.resolve("add")
    assert t.input_type == "rust_code"
    assert pipeline_mode_for_predefined(t, "hax") == "rust_code_hax"
    assert pipeline_mode_for_predefined(t, "aeneas") == "rust_code_aeneas"


def test_pipeline_mode_for_input_supports_aeneas_variants() -> None:
    assert pipeline_mode_for_input("rust_code") == "rust_code_aeneas"
    assert pipeline_mode_for_input("rust_code", "hax") == "rust_code_hax"
    assert pipeline_mode_for_input("rust_code", "aeneas") == "rust_code_aeneas"
    assert pipeline_mode_for_input("cargo_crate", "aeneas") == "cargo_crate_aeneas"
    assert pipeline_mode_for_input("natural_language") == "natural_language_aeneas"
    assert pipeline_mode_for_input("natural_language", "hax") == "natural_language_hax"
    assert pipeline_mode_for_input("natural_language", "aeneas") == "natural_language_aeneas"


def test_materialize_writes_config(tmp_path: Path) -> None:
    loader = PredefinedTaskLoader()
    task = loader.resolve("add")
    mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = mgr.create("b1", input_type=task.input_type, overwrite=True)
    PredefinedTaskLoader.materialize(ws, task)
    cfg = BenchmarkWorkspace.load_config(ws)
    assert cfg.task_id == "add"
    assert (ws / "src" / "lib.rs").read_text(encoding="utf-8")


def test_materialize_cargo_crate_keeps_benchmark_dev_dependencies(tmp_path: Path) -> None:
    loader = PredefinedTaskLoader()
    task = loader.resolve("crate_sliding_window_stats")
    mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = mgr.create("crate-run", input_type=task.input_type, overwrite=True)

    PredefinedTaskLoader.materialize(ws, task)

    cargo_toml = (ws / "Cargo.toml").read_text(encoding="utf-8")
    assert 'name = "sliding_window_stats"' in cargo_toml
    assert "[dev-dependencies]" in cargo_toml
    assert 'proptest = "1.11.0"' in cargo_toml
    assert 'cargo-llvm-cov = "0.8.5"' in cargo_toml



def test_duplicate_task_id_errors(
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch) -> None:
    import src.benchmark.loader.predefined as pd

    d1 = tmp_path / "a" / "x"
    d1.mkdir(parents=True)
    (d1 / "task.yaml").write_text(
        "task_id: dup\nname: A\ninput_type: rust_code\n", encoding="utf-8"
    )
    (d1 / "input.rs").write_text("//x", encoding="utf-8")
    d2 = tmp_path / "b" / "y"
    d2.mkdir(parents=True)
    (d2 / "task.yaml").write_text(
        "task_id: dup\nname: B\ninput_type: rust_code\n", encoding="utf-8"
    )
    (d2 / "input.rs").write_text("//y", encoding="utf-8")

    monkeypatch.setattr(pd, "TASKS_ROOT", tmp_path)
    loader = PredefinedTaskLoader(tmp_path)
    with pytest.raises(ValueError, match="Duplicate"):
        loader.resolve("dup")
