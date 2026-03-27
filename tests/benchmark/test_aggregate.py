"""Tests for benchmark aggregate metrics."""

from __future__ import annotations

import json

from src.benchmark.aggregate import aggregate_batch, compute_flaky_rate


def _metrics(
    *,
    lean_valid: bool,
    build: bool = True,
    tests_once: bool = True,
    hax: bool = True,
    lake: bool = True,
    quality: float = 0.5,
    score: float = 0.4,
    coverage: float = 0.8,
    tokens: int = 100,
    elapsed: float = 12.0,
) -> dict:
    return {
        "lean": {"lean_valid": lean_valid},
        "pipeline": {
            "build_passed": build,
            "tests_passed_once": tests_once,
            "hax_passed": hax,
            "lake_passed": lake,
        },
        "scoring": {"quality": quality, "score": score},
        "coverage": {"coverage": coverage},
        "tokens": {"tokens_total": tokens},
        "timing": {"elapsed_seconds_total": elapsed},
    }


def test_flaky_rate() -> None:
    assert compute_flaky_rate(5, 10) == 0.5
    assert compute_flaky_rate(0, 8) == 0.0
    assert compute_flaky_rate(8, 8) == 0.0
    assert compute_flaky_rate(0, 0) == 0.0


def test_aggregate_batch_success_rates(tmp_path) -> None:
    batch = tmp_path / "batch"
    run_dirs = []
    for i in range(4):
        rd = batch / f"run_{i:03d}"
        (rd / "results").mkdir(parents=True)
        ok = i % 2 == 0
        (rd / "results" / "metrics.json").write_text(
            json.dumps(_metrics(lean_valid=ok, lake=ok)),
            encoding="utf-8",
        )
        run_dirs.append(rd)

    agg = aggregate_batch(
        task_id="t1",
        model="m",
        input_type="rust_code",
        batch_dir=batch,
        run_dirs=run_dirs,
    )
    assert agg["runs_total"] == 4
    assert agg["success_rate"] == 0.5
    assert agg["lean_valid_rate"] == 0.5
    assert agg["flaky_rate"] == 0.5
    assert agg["mean_tokens_total"] == 100.0
    assert agg["mean_quality_lean"] == 0.0
    assert "mean_efficiency_denominator" in agg


def test_aggregate_verina_success(tmp_path) -> None:
    rd = tmp_path / "run_001"
    (rd / "results").mkdir(parents=True)
    (rd / "results" / "metrics.json").write_text(
        json.dumps(
            {
                "lean": {"lean_valid": True},
                "pipeline": {"lake_passed": True},
                "scoring": {"quality": 0.2, "score": 0.1},
                "coverage": {"coverage": None},
                "tokens": {"tokens_total": 50},
                "timing": {"elapsed_seconds_total": 5.0},
            }
        ),
        encoding="utf-8",
    )
    agg = aggregate_batch(
        task_id="v",
        model="m",
        input_type="verina",
        batch_dir=tmp_path,
        run_dirs=[rd],
    )
    assert agg["success_rate"] == 1.0
    assert agg["runs_total"] == 1
