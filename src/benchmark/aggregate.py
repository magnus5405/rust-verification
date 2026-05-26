"""Aggregate metrics over repeated benchmark runs (CLI batch output)."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.benchmark.scoring.metrics import V1BenchmarkMetrics


def _pipeline_success_for_aggregate(input_type: str, pipeline: Dict[str, Any]) -> bool:
    """Full-benchmark success for aggregation (documented in aggregate.json)."""
    # rust_code, natural_language, cargo_crate, and unknown full pipelines
    return bool(
        pipeline.get("build_passed")
        and pipeline.get("tests_passed_once")
        and pipeline.get("lake_passed")
    )


def _load_run_metrics(metrics_path: Path) -> Optional[Dict[str, Any]]:
    if not metrics_path.is_file():
        return None
    try:
        raw: Any = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if isinstance(raw, dict):
        return raw
    return None


def compute_flaky_rate(successes: int, runs_total: int) -> float:
    """Instability of binary outcomes: min(k, n-k) / n (0 if n==0)."""
    if runs_total <= 0:
        return 0.0
    k = max(0, min(successes, runs_total))
    return min(k, runs_total - k) / runs_total


def aggregate_batch(
    *,
    task_id: str,
    model: str,
    input_type: str,
    batch_dir: Path,
    run_dirs: List[Path],
) -> Dict[str, Any]:
    """Build aggregate.json payload from per-run ``results/metrics.json`` files."""
    runs_total = len(run_dirs)
    run_references: List[Dict[str, str]] = []
    lean_valid_flags: List[bool] = []
    success_flags: List[bool] = []
    qualities: List[float] = []
    scores: List[float] = []
    coverages: List[float] = []
    tokens: List[int] = []
    elapsed: List[float] = []
    quality_leans: List[float] = []
    quality_units: List[float] = []
    quality_props: List[float] = []
    eff_denoms: List[float] = []
    eff_log_toks: List[float] = []
    eff_log_times: List[float] = []

    success_semantics = {
        "run_success": ("build_passed && tests_passed_once && lake_passed && !lake_has_sorry"),
        "lean_valid_rate": "fraction of runs with lean.lean_valid true in metrics",
        "flaky_rate": "min(successes, failures) / runs_total on run_success",
    }

    for rd in run_dirs:
        mp = rd / "results" / "metrics.json"
        run_references.append(
            {
                "run_dir": str(rd.resolve()),
                "metrics_path": str(mp.resolve()) if mp.is_file() else "",
            }
        )

        v1 = V1BenchmarkMetrics.from_json_file(mp)

        if v1 is not None:
            lean_valid = v1.lean.lean_valid
        else:
            lean_valid = False

        data = _load_run_metrics(mp)
        if not data:
            lean_valid_flags.append(False)
            success_flags.append(False)
            continue
        pipeline = data.get("pipeline") or {}
        lean = data.get("lean") or {}
        scoring = data.get("scoring") or {}
        cov = data.get("coverage") or {}
        timing = data.get("timing") or {}
        tok = data.get("tokens") or {}

        lv = lean_valid
        lean_valid_flags.append(lv)
        success_flags.append( (_pipeline_success_for_aggregate(input_type, pipeline)) and lv)

        q = scoring.get("quality")
        if isinstance(q, (int, float)):
            qualities.append(float(q))
        s = scoring.get("score")
        if isinstance(s, (int, float)):
            scores.append(float(s))
        c = cov.get("coverage")
        if isinstance(c, (int, float)):
            coverages.append(float(c))
        tt = tok.get("tokens_total")
        if isinstance(tt, int):
            tokens.append(tt)
        el = timing.get("elapsed_seconds_total")
        if isinstance(el, (int, float)):
            elapsed.append(float(el))

        for key, bucket in (
            ("quality_lean", quality_leans),
            ("quality_unit", quality_units),
            ("quality_prop", quality_props),
            ("efficiency_denominator", eff_denoms),
            ("efficiency_log_tokens_term", eff_log_toks),
            ("efficiency_log_time_term", eff_log_times),
        ):
            v = scoring.get(key)
            if isinstance(v, (int, float)):
                bucket.append(float(v))

    successes = sum(1 for x in success_flags if x)
    lean_ok = sum(1 for x in lean_valid_flags if x)

    def _mean(xs: List[float]) -> float:
        return float(sum(xs) / len(xs)) if xs else 0.0

    def _median(xs: List[float]) -> float:
        return float(statistics.median(xs)) if xs else 0.0

    def _pstdev(xs: List[float]) -> float:
        if len(xs) < 2:
            return 0.0
        return float(statistics.pstdev(xs))

    agg: Dict[str, Any] = {
        "task_id": task_id,
        "model": model,
        "input_type": input_type,
        "batch_dir": str(batch_dir.resolve()),
        "runs_total": runs_total,
        "success_rate": successes / runs_total if runs_total else 0.0,
        "lean_valid_rate": lean_ok / runs_total if runs_total else 0.0,
        "mean_quality": _mean(qualities),
        "median_quality": _median(qualities),
        "std_quality": _pstdev(qualities),
        "mean_score": _mean(scores),
        "median_score": _median(scores),
        "std_score": _pstdev(scores),
        "mean_coverage": _mean(coverages),
        "mean_tokens_total": _mean([float(t) for t in tokens]) if tokens else 0.0,
        "mean_elapsed_seconds": _mean(elapsed),
        "mean_quality_lean": _mean(quality_leans),
        "mean_quality_unit": _mean(quality_units),
        "mean_quality_prop": _mean(quality_props),
        "mean_efficiency_denominator": _mean(eff_denoms),
        "mean_efficiency_log_tokens_term": _mean(eff_log_toks),
        "mean_efficiency_log_time_term": _mean(eff_log_times),
        "flaky_rate": compute_flaky_rate(successes, runs_total),
        "success_semantics": success_semantics,
        "run_references": run_references,
        "per_run": {
            "run_success": success_flags,
            "lean_valid": lean_valid_flags,
        },
    }
    return agg


def write_aggregate_json(batch_dir: Path, payload: Dict[str, Any]) -> Path:
    batch_dir.mkdir(parents=True, exist_ok=True)
    out = batch_dir / "aggregate.json"
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return out
