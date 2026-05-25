"""Typed structures for normalized benchmark reporting data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.benchmark.scoring.metrics import V1BenchmarkMetrics

@dataclass
class TaskRun:
    """One run of one (task, model) cell: batch directory plus optional metrics.json data."""
    batch_dir: Path
    metrics: TaskRunMetrics

@dataclass
class TaskRunMetrics:
    """Metrics extracted from one run of one (task, model) cell, with optional fields for all metrics we care about."""
    elapsed_seconds_task: Dict[str, float]
    lean_valid: Optional[bool] = None
    build_passed: Optional[bool] = None
    tests_passed_once: Optional[bool] = None
    hax_passed: Optional[bool] = None
    lake_passed: Optional[bool] = None
    quality_lean: Optional[float] = None
    quality_unit: Optional[float] = None
    quality_prop: Optional[float] = None
    coverage: Optional[float] = None
    tokens_total: Optional[int] = None
    elapsed_seconds_total: Optional[float] = None
    scoring: Optional[float] = None

    @classmethod
    def from_v1_metrics(cls, metrics: V1BenchmarkMetrics) -> "TaskRunMetrics":
        # Build a list of tuples of (field_name, field_value) for all fields in metrics.timing dataclass
        timing_fields = [(k, v) for k, v in metrics.timing.__dict__.items() if isinstance(v, (int, float))]
        elapsed_seconds_task = {
            k: float(v)
            for k, v in timing_fields
        }
        return cls(
            lean_valid=metrics.lean.lean_valid,
            build_passed=metrics.pipeline.build_passed,
            tests_passed_once=metrics.pipeline.tests_passed_once,
            hax_passed=metrics.pipeline.hax_passed,
            lake_passed=metrics.pipeline.lake_passed,
            quality_lean=metrics.scoring.quality_lean,
            quality_unit=metrics.scoring.quality_unit,
            quality_prop=metrics.scoring.quality_prop,
            coverage=metrics.coverage.coverage,
            tokens_total=metrics.tokens.tokens_total,
            elapsed_seconds_task=elapsed_seconds_task,
            elapsed_seconds_total=metrics.timing.elapsed_seconds_total,
            scoring=metrics.scoring.score,
        )

@dataclass
class TaskModelCell:
    """One (task, model) benchmark cell: optional batch aggregate plus per-run metrics."""
    runs: List[TaskRun]
    task_id: str
    model: str
    input_type: str
    batch_dir: Optional[Path]
    aggregate: Optional[Dict[str, Any]]
    """Distinct label for plots/CSV when several cells share the same task_id+model (e.g. entire-tree mode)."""
    report_task_id: Optional[str] = None

    @property
    def task_label(self) -> str:
        """Task axis label: disambiguated when :attr:`report_task_id` is set."""
        return self.report_task_id if self.report_task_id else self.task_id

    @property
    def n_runs(self) -> int:
        return len(self.runs)

    @property
    def has_repeated_runs(self) -> bool:
        return self.n_runs >= 2

    def scores_from_runs(self) -> List[float]:
        out: List[float] = []
        for run in self.runs:
            if not run.metrics:
                continue
            scoring = run.metrics.scoring
            if isinstance(scoring, (int, float)):
                out.append(float(scoring))
        return out

    def mean_score_value(self) -> Optional[float]:
        agg = self.aggregate or {}
        ms = agg.get("mean_score")
        if isinstance(ms, (int, float)):
            return float(ms)
        scores = self.scores_from_runs()
        if scores:
            return sum(scores) / len(scores)
        return None

    def success_rate(self) -> Optional[float]:
        agg = self.aggregate
        if agg:
            r = agg.get("success_rate")
            if isinstance(r, (int, float)):
                return float(r)
        flags = self._per_run_success_flags()
        if flags is not None:
            return sum(1 for x in flags if x) / len(flags) if flags else None
        return None

    def lean_valid_rate(self) -> Optional[float]:
        agg = self.aggregate
        if agg:
            r = agg.get("lean_valid_rate")
            if isinstance(r, (int, float)):
                return float(r)
        flags = self._per_run_lean_flags()
        if flags is not None:
            return sum(1 for x in flags if x) / len(flags) if flags else None
        return None

    def _per_run_success_flags(self) -> Optional[List[bool]]:
        agg = self.aggregate or {}
        pr = agg.get("per_run") or {}
        rs = pr.get("run_success")
        if isinstance(rs, list) and rs and all(isinstance(x, bool) for x in rs):
            return list(rs)
        return self._success_from_metrics()

    def _per_run_lean_flags(self) -> Optional[List[bool]]:
        agg = self.aggregate or {}
        pr = agg.get("per_run") or {}
        lv = pr.get("lean_valid")
        if isinstance(lv, list) and lv and all(isinstance(x, bool) for x in lv):
            return list(lv)
        return self._lean_from_metrics()

    def _success_from_metrics(self) -> Optional[List[bool]]:
        result: List[bool] = []
        for run in self.runs:
            result.append(
                bool(
                    run.metrics.build_passed
                    and run.metrics.tests_passed_once
                    and run.metrics.hax_passed
                    and run.metrics.lake_passed
                )
            )
        return result

    def _lean_from_metrics(self) -> Optional[List[bool]]:
        out: List[bool] = []
        for run in self.runs:
            if not run.metrics:
                out.append(False)
                continue
            out.append(bool(run.metrics.lean_valid))
        return out if self.runs else None

    def mean_coverage(self) -> Optional[float]:
        agg = self.aggregate or {}
        mc = agg.get("mean_coverage")
        if isinstance(mc, (int, float)):
            return float(mc)
        covs: List[float] = []
        for run in self.runs:
            if not run.metrics:
                continue
            c = run.metrics.coverage
            if isinstance(c, (int, float)):
                covs.append(float(c))
        if covs:
            return sum(covs) / len(covs)
        return None

    def mean_tokens(self) -> Optional[float]:
        agg = self.aggregate or {}
        mt = agg.get("mean_tokens_total")
        if isinstance(mt, (int, float)):
            return float(mt)
        ts: List[int] = []
        for run in self.runs:
            if not run.metrics:
                continue
            t = run.metrics.tokens_total
            if isinstance(t, int):
                ts.append(t)
        if ts:
            return float(sum(ts) / len(ts))
        return None

    def mean_elapsed(self) -> Optional[float]:
        agg = self.aggregate or {}
        me = agg.get("mean_elapsed_seconds")
        if isinstance(me, (int, float)):
            return float(me)
        es: List[float] = []
        for run in self.runs:
            if not run.metrics:
                continue
            el = run.metrics.elapsed_seconds_total
            if isinstance(el, (int, float)):
                es.append(float(el))
        if es:
            return sum(es) / len(es)
        return None

    def mean_quality_components(self) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """Mean quality_lean, quality_unit, quality_prop across runs (None if any run missing keys)."""
        leans: List[float] = []
        units: List[float] = []
        props: List[float] = []
        for run in self.runs:
            if not run.metrics:
                return None, None, None
            qa = run.metrics.quality_lean
            qb = run.metrics.quality_unit
            qc = run.metrics.quality_prop
            if (
                not isinstance(qa, (int, float))
                or not isinstance(qb, (int, float))
                or not isinstance(qc, (int, float))
            ):
                return None, None, None
            leans.append(float(qa))
            units.append(float(qb))
            props.append(float(qc))
        if not leans:
            return None, None, None
        n = len(leans)
        return sum(leans) / n, sum(units) / n, sum(props) / n

    def mean_timing_components(self) -> Dict[str, float]:
        """Per-run means of each ``timing.elapsed_seconds_*`` field except ``elapsed_seconds_total``."""
        sums: Dict[str, float] = {}
        counts: Dict[str, int] = {}
        for run in self.runs:
            if not run.metrics:
                continue
            timing = run.metrics.elapsed_seconds_task
            
            for k, v in timing.items():
                if not k.startswith("elapsed_seconds_"):
                    continue
                if k == "elapsed_seconds_total":
                    continue

                sums[k] = sums.get(k, 0.0) + float(v)
                counts[k] = counts.get(k, 0) + 1
        out: Dict[str, float] = {}
        for k in sums:
            c = counts.get(k, 0)
            if c > 0:
                out[k] = sums[k] / c
        return out


@dataclass
class ReportDataset:
    """All cells loaded for one report invocation."""

    cells: List[TaskModelCell]
    warnings: List[str]

    def tasks(self) -> List[str]:
        return sorted({c.task_label for c in self.cells})

    def models(self) -> List[str]:
        return sorted({c.model for c in self.cells})
