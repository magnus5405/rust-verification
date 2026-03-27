"""Typed structures for normalized benchmark reporting data."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class TaskModelCell:
    """One (task, model) benchmark cell: optional batch aggregate plus per-run metrics."""

    task_id: str
    model: str
    input_type: str
    batch_dir: Optional[Path]
    aggregate: Optional[Dict[str, Any]]
    runs: List[Tuple[Path, Optional[Dict[str, Any]]]] = field(default_factory=list)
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
        for _, m in self.runs:
            if not m:
                continue
            sc = (m.get("scoring") or {}).get("score")
            if isinstance(sc, (int, float)):
                out.append(float(sc))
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
        it = self.input_type or ""
        out: List[bool] = []
        for _, m in self.runs:
            if not m:
                out.append(False)
                continue
            pipeline = m.get("pipeline") or {}
            if it == "verina":
                out.append(bool(pipeline.get("lake_passed")))
            else:
                out.append(
                    bool(
                        pipeline.get("build_passed")
                        and pipeline.get("tests_passed_once")
                        and pipeline.get("hax_passed")
                        and pipeline.get("lake_passed")
                    )
                )
        return out if self.runs else None

    def _lean_from_metrics(self) -> Optional[List[bool]]:
        out: List[bool] = []
        for _, m in self.runs:
            if not m:
                out.append(False)
                continue
            lean = m.get("lean") or {}
            out.append(bool(lean.get("lean_valid")))
        return out if self.runs else None

    def mean_coverage(self) -> Optional[float]:
        agg = self.aggregate or {}
        mc = agg.get("mean_coverage")
        if isinstance(mc, (int, float)):
            return float(mc)
        covs: List[float] = []
        for _, m in self.runs:
            if not m:
                continue
            c = (m.get("coverage") or {}).get("coverage")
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
        for _, m in self.runs:
            if not m:
                continue
            t = (m.get("tokens") or {}).get("tokens_total")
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
        for _, m in self.runs:
            if not m:
                continue
            el = (m.get("timing") or {}).get("elapsed_seconds_total")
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
        for _, m in self.runs:
            if not m:
                return None, None, None
            sc = m.get("scoring") or {}
            qa = sc.get("quality_lean")
            qb = sc.get("quality_unit")
            qc = sc.get("quality_prop")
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
        for _, m in self.runs:
            if not m:
                continue
            t = m.get("timing")
            if not isinstance(t, dict):
                continue
            for k, v in t.items():
                if not isinstance(k, str) or not k.startswith("elapsed_seconds_"):
                    continue
                if k == "elapsed_seconds_total":
                    continue
                if not isinstance(v, (int, float)):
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

    cells: List[TaskModelCell] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def tasks(self) -> List[str]:
        return sorted({c.task_label for c in self.cells})

    def models(self) -> List[str]:
        return sorted({c.model for c in self.cells})
