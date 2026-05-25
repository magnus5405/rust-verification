"""Tests for benchmark reporting loader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.benchmark.reporting.loader import load_report_dataset
from src.benchmark.reporting.models import TaskModelCell, TaskRun, TaskRunMetrics
from src.benchmark.scoring.metrics import V1BenchmarkMetrics


def _metrics(
    score: float = 0.5,
    task_id: str = "t1",
    model: str = "m1",
) -> dict[str, object]:
    return {
        "meta": {"task_id": task_id, "input_type": "rust_code", "model": model},
        "model": model,
        "scoring": {
            "score": score,
            "quality": 0.6,
            "quality_lean": 0.25,
            "quality_unit": 0.2,
            "quality_prop": 0.15,
        },
        "pipeline": {
            "build_passed": True,
            "tests_passed_once": True,
            "hax_passed": True,
            "lake_passed": True,
        },
        "lean": {"lean_valid": True},
        "coverage": {"coverage": 0.9},
        "tokens": {"tokens_total": 100},
        "timing": {"elapsed_seconds_total": 10.0},
    }



def test_load_single_run_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "solo"
    (ws / "results").mkdir(parents=True)
    (ws / "results" / "metrics.json").write_text(
        json.dumps(_metrics(score=0.33, task_id="tid", model="mid")),
        encoding="utf-8",
    )
    (ws / "config.yaml").write_text("name: solo\n", encoding="utf-8")

    ds = load_report_dataset([ws])
    assert len(ds.cells) == 1
    assert ds.cells[0].n_runs == 1
    assert ds.cells[0].mean_score_value() == pytest.approx(0.33)


def test_task_model_filter(tmp_path: Path) -> None:
    batch = tmp_path / "b1"
    rd = batch / "run_001"



    (rd / "results").mkdir(parents=True)

    metrics = _metrics(score=0.5, task_id="keep_me", model="gpt_model")

    (rd / "results" / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")

    ds = load_report_dataset([tmp_path], task_filters=["other"])
    assert len(ds.cells) == 0
    ds2 = load_report_dataset([tmp_path], task_filters=["keep_me"], model_filters=["gpt"])
    assert len(ds2.cells) == 1



def test_mean_timing_components_averages_runs(tmp_path: Path) -> None:
    """Per-component timing means exclude elapsed_seconds_total."""
    r1 = tmp_path / "run_001"
    r2 = tmp_path / "run_002"
    for rd, llm in ((r1, 10.0), (r2, 30.0)):
        (rd / "results").mkdir(parents=True)
        m = _metrics()
        m["timing"] = {
            "elapsed_seconds_total": 100.0,
            "elapsed_seconds_llm_turn": llm,
            "elapsed_seconds_read": 1.0,
        }
        (rd / "results" / "metrics.json").write_text(json.dumps(m), encoding="utf-8")
    m1 = V1BenchmarkMetrics.from_json_file(r1 / "results" / "metrics.json")
    m2 = V1BenchmarkMetrics.from_json_file(r2 / "results" / "metrics.json")
    assert isinstance(m1, V1BenchmarkMetrics)
    assert isinstance(m2, V1BenchmarkMetrics)

    run1 = TaskRun(batch_dir=r1.resolve(), metrics=TaskRunMetrics.from_v1_metrics(m1))
    run2 = TaskRun(batch_dir=r2.resolve(), metrics=TaskRunMetrics.from_v1_metrics(m2))

    cell = TaskModelCell(
        task_id="t",
        model="m",
        input_type="rust_code",
        batch_dir=None,
        aggregate=None,
        runs=[run1, run2],
    )
    parts = cell.mean_timing_components()
    assert parts["elapsed_seconds_llm_turn"] == pytest.approx(20.0)
    assert parts["elapsed_seconds_read"] == pytest.approx(1.0)
    assert "elapsed_seconds_total" not in parts


def test_disambiguate_duplicate_task_model(tmp_path: Path) -> None:
    """Same task_id+model in two batches must get distinct report labels (heatmaps, CSV)."""
    for name in ("batch_a", "batch_b"):
        b = tmp_path / name
        rd = b / "run_001"
        (rd / "results").mkdir(parents=True)
        (rd / "results" / "metrics.json").write_text(
            json.dumps(_metrics(score=0.5, task_id="same_task", model="same_model")),
            encoding="utf-8",
        )
        agg = {
            "task_id": "same_task",
            "model": "same_model",
            "input_type": "rust_code",
            "batch_dir": str(b),
            "runs_total": 1,
            "success_rate": 1.0,
            "lean_valid_rate": 1.0,
            "mean_score": 0.5,
            "run_references": [{"run_dir": str(rd.resolve())}],
            "per_run": {"run_success": [True], "lean_valid": [True]},
        }
        (b / "aggregate.json").write_text(json.dumps(agg), encoding="utf-8")

    ds = load_report_dataset([tmp_path])
    assert len(ds.cells) == 2
    labels = {c.task_label for c in ds.cells}
    assert len(labels) == 2
    assert all(c.report_task_id for c in ds.cells)
    assert all("same_task" in c.task_label for c in ds.cells)
