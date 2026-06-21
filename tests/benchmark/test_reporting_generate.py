"""Smoke test for full report generation (requires matplotlib)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("matplotlib")
pytest.importorskip("pandas")

from src.benchmark.reporting.report import (  # noqa: E402
    ReportConfig,
    _order_tasks_by_mean_value,
    _normalize_lean_valid_model_labels,
    _normalize_stacked_quality_model_labels,
    generate_report,
)


def _metrics(score: float) -> dict[str, object]:
    return {
        "meta": {"task_id": "t1", "input_type": "rust_code", "model": "m1"},
        "model": "m1",
        "scoring": {
            "score": score,
            "quality": 0.5,
            "quality_lean": 0.25,
            "quality_unit": 0.15,
            "quality_prop": 0.1,
        },
        "pipeline": {
            "build_passed": True,
            "tests_passed_once": True,
            "hax_passed": True,
            "lake_passed": True,
        },
        "lean": {"lean_valid": True},
        "coverage": {"coverage": 0.85},
        "tokens": {"tokens_total": 200},
        "timing": {
            "elapsed_seconds_total": 15.0,
            "elapsed_seconds_llm_turn": 8.0,
            "elapsed_seconds_lake_build": 4.0,
            "elapsed_seconds_test": 3.0,
        },
    }


def test_generate_report_smoke(tmp_path: Path) -> None:
    batch = tmp_path / "in" / "t1" / "m1"
    run_dirs = []
    for i in range(3):
        rd = batch / f"run_{i + 1:03d}"
        (rd / "results").mkdir(parents=True)
        (rd / "results" / "metrics.json").write_text(
            json.dumps(_metrics(score=0.3 + i * 0.05)), encoding="utf-8"
        )
        run_dirs.append(rd)
    agg = {
        "task_id": "t1",
        "model": "m1",
        "input_type": "rust_code",
        "batch_dir": str(batch),
        "runs_total": 3,
        "success_rate": 1.0,
        "lean_valid_rate": 1.0,
        "mean_score": 0.35,
        "mean_coverage": 0.85,
        "mean_tokens_total": 200.0,
        "mean_elapsed_seconds": 15.0,
        "run_references": [{"run_dir": str(r.resolve())} for r in run_dirs],
        "per_run": {"run_success": [True, True, True], "lean_valid": [True, True, True]},
    }
    (batch / "aggregate.json").write_text(json.dumps(agg), encoding="utf-8")

    out = tmp_path / "out"
    res = generate_report(
        ReportConfig(
            input_paths=[tmp_path / "in"],
            output_dir=out,
            formats="png",
        )
    )
    assert res.ok
    assert (out / "summary.json").is_file()
    assert (out / "summary.csv").is_file()
    assert (out / "report.md").is_file()
    pngs = list(out.glob("*.png"))
    assert len(pngs) >= 1
    assert (out / "timing_breakdown_by_model.png").is_file()


def test_order_tasks_by_mean_value_sorts_descending() -> None:
    tasks = ["alpha", "beta", "gamma", "delta"]
    matrix = np.array(
        [
            [0.2, 0.4],
            [0.8, 0.9],
            [np.nan, np.nan],
            [0.5, 0.5],
        ]
    )

    ordered_tasks, ordered_matrix = _order_tasks_by_mean_value(tasks, matrix)

    assert ordered_tasks == ["beta", "delta", "alpha", "gamma"]
    assert np.allclose(ordered_matrix[:3], np.array([[0.8, 0.9], [0.5, 0.5], [0.2, 0.4]]))
    assert np.isnan(ordered_matrix[3]).all()


def test_normalize_lean_valid_model_labels_maps_known_models() -> None:
    models = [
        "deepseek-v4-pro:cloud",
        "gemma4:26b",
        "gpt-oss:20b",
        "kimi-k2.6:cloud",
        "qwen3.5:397b-cloud",
        "other-model",
    ]

    assert _normalize_lean_valid_model_labels(models) == [
        "DeepSeek-V4-Pro",
        "Gemma 4 26B",
        "GPT-oss 20B",
        "Kimi K2.6",
        "Qwen 3.5 397B",
        "other-model",
    ]


def test_normalize_stacked_quality_model_labels_maps_known_models() -> None:
    models = [
        "deepseek-v4-pro:cloud",
        "gemma4:26b",
        "gpt-oss:20b",
        "kimi-k2.6:cloud",
        "qwen3.5:397b-cloud",
        "other-model",
    ]

    assert _normalize_stacked_quality_model_labels(models) == [
        "DeepSeek-V4-Pro",
        "Gemma 4 26B",
        "GPT-oss 20B",
        "Kimi K2.6",
        "Qwen 3.5 397B",
        "other-model",
    ]
