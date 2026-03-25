"""Tests for predefined task loader."""

from __future__ import annotations

import pytest

from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_predefined,
)
from src.benchmark.workspace import BenchmarkWorkspace


def test_list_tasks_contains_add_two() -> None:
    loader = PredefinedTaskLoader()
    tasks = loader.list_tasks()
    ids = [t.task_id for t in tasks]
    assert "add_two" in ids
    assert "safe_square" in ids


def test_resolve_add_two() -> None:
    loader = PredefinedTaskLoader()
    t = loader.resolve("add_two")
    assert t.input_type == "rust_code"
    assert pipeline_mode_for_predefined(t) == "rust_code"


def test_materialize_writes_config(tmp_path) -> None:
    loader = PredefinedTaskLoader()
    task = loader.resolve("add_two")
    mgr = BenchmarkWorkspace(base_dir=tmp_path)
    ws = mgr.create("b1", input_type=task.input_type, overwrite=True)
    PredefinedTaskLoader.materialize(ws, task)
    cfg = BenchmarkWorkspace.load_config(ws)
    assert cfg.task_id == "add_two"
    assert (ws / "src" / "lib.rs").read_text(encoding="utf-8")


def test_duplicate_task_id_errors(tmp_path, monkeypatch) -> None:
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
