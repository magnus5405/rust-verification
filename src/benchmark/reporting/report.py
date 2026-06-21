"""Generate comparison reports: tables, markdown, and plots."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from src.benchmark.reporting.loader import load_report_dataset
from src.benchmark.reporting.models import TaskModelCell
from src.benchmark.workspace import BENCHMARKS_ROOT
from src.benchmark.reporting.plots import (
    FormatKind,
    order_timing_stack_keys,
    plot_coverage_by_model,
    plot_efficiency_combined,
    plot_efficiency_scatter,
    plot_heatmap,
    plot_mean_score_by_model,
    plot_score_boxplot_by_model,
    plot_stacked_quality,
    plot_timing_stacked_by_model,
)


@dataclass
class ReportConfig:
    input_paths: List[Path]
    output_dir: Path
    task_filters: Optional[List[str]] = None
    model_filters: Optional[List[str]] = None
    formats: FormatKind = "png"
    progress: Optional[
        Callable[[str], None]
    ] = None  # live status; may be called from a worker thread


@dataclass
class ReportResult:
    output_paths: List[Path] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    ok: bool = True


def _entire_benchmarks_tree_input(cfg: ReportConfig) -> bool:
    """True when the report loads exactly the repo ``benchmarks/`` root (launcher “entire tree”)."""
    if len(cfg.input_paths) != 1:
        return False
    return cfg.input_paths[0].expanduser().resolve() == BENCHMARKS_ROOT.resolve()


def _cell_row(cell: TaskModelCell) -> Dict[str, Any]:
    ms = cell.mean_score_value()
    ql, qu, qp = cell.mean_quality_components()
    return {
        "task_id": cell.task_label,
        "model": cell.model,
        "input_type": cell.input_type,
        "n_runs": cell.n_runs,
        "has_aggregate": cell.aggregate is not None,
        "mean_score": ms,
        "success_rate": cell.success_rate(),
        "lean_valid_rate": cell.lean_valid_rate(),
        "mean_coverage": cell.mean_coverage(),
        "mean_tokens_total": cell.mean_tokens(),
        "mean_elapsed_seconds": cell.mean_elapsed(),
        "mean_quality_lean": ql,
        "mean_quality_unit": qu,
        "mean_quality_prop": qp,
        "batch_dir": str(cell.batch_dir) if cell.batch_dir else "",
    }


def _emit(cfg: ReportConfig, msg: str) -> None:
    if cfg.progress:
        cfg.progress(msg)


def _mirror_outputs(files: List[Path], dest_dir: Path) -> List[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    mirrored: List[Path] = []
    for src in files:
        if not src.is_file():
            continue
        dst = dest_dir / src.name
        shutil.copy2(src, dst)
        mirrored.append(dst)
    return mirrored


def _order_tasks_by_mean_value(tasks: List[str], matrix: np.ndarray) -> tuple[List[str], np.ndarray]:
    """Sort tasks by descending row mean, with alphabetical tie-breaking."""
    if not tasks:
        return tasks, matrix

    task_order: List[tuple[str, float, int]] = []
    for index, task in enumerate(tasks):
        row = matrix[index]
        valid_values = [float(value) for value in row.tolist() if not np.isnan(value)]
        mean_value = sum(valid_values) / len(valid_values) if valid_values else float("-inf")
        task_order.append((task, mean_value, index))

    ordered_indices: List[int] = [
        index
        for _task, _mean_value, index in sorted(task_order, key=lambda item: (-item[1], item[0]))
    ]
    return [tasks[index] for index in ordered_indices], matrix[ordered_indices, :]


LEAN_VALID_MODEL_LABELS: Dict[str, str] = {
    "deepseek-v4-pro:cloud": "DeepSeek-V4-Pro",
    "gemma4:26b": "Gemma 4 26B",
    "gpt-oss:20b": "GPT-oss 20B",
    "kimi-k2.6:cloud": "Kimi K2.6",
    "qwen3.5:397b-cloud": "Qwen 3.5 397B",
}


def _normalize_lean_valid_model_labels(models: List[str]) -> List[str]:
    return [LEAN_VALID_MODEL_LABELS.get(model, model) for model in models]


def _normalize_stacked_quality_model_labels(models: List[str]) -> List[str]:
    return [LEAN_VALID_MODEL_LABELS.get(model, model) for model in models]


def generate_report(cfg: ReportConfig) -> ReportResult:
    result = ReportResult()
    _emit(cfg, "Loading benchmark datasets…")
    ds = load_report_dataset(
        cfg.input_paths,
        task_filters=cfg.task_filters,
        model_filters=cfg.model_filters,
        progress=cfg.progress,
        entire_benchmarks_tree=_entire_benchmarks_tree_input(cfg),
    )
    result.warnings = list(ds.warnings)
    _emit(cfg, f"Dataset: {len(ds.cells)} cells after filters ({len(ds.warnings)} warnings).")
    out_dir = cfg.output_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = cfg.formats
    _emit(cfg, f"Output directory: {out_dir}")

    if not ds.cells:
        _emit(cfg, "No cells to plot; writing summary stub.")
        result.ok = False
        result.warnings.append("No benchmark cells loaded; skipping plots.")
        result.summary = {
            "cells": [],
            "warnings": result.warnings,
            "outputs": [],
            "plot_notes": {},
        }
        sp = out_dir / "summary.json"
        sp.write_text(json.dumps(result.summary, indent=2), encoding="utf-8")
        result.output_paths.append(sp)
        return result

    rows = [_cell_row(c) for c in ds.cells]
    df = pd.DataFrame(rows)
    csv_path = out_dir / "summary.csv"
    _emit(cfg, f"Writing {csv_path.name}…")
    df.to_csv(csv_path, index=False)
    result.output_paths.append(csv_path)

    plot_notes: Dict[str, str] = {}

    # 1) Mean score by model (one value per cell per model)
    model_scores: Dict[str, List[float]] = {}
    for c in ds.cells:
        msv = c.mean_score_value()
        if msv is None:
            continue
        model_scores.setdefault(c.model, []).append(msv)
    if model_scores:
        _emit(cfg, "Plot: mean score by model…")
        result.output_paths.extend(
            plot_mean_score_by_model(
                model_scores, out_dir / "score_by_model", fmt, progress=cfg.progress
            )
        )
    else:
        plot_notes["score_by_model"] = "Skipped: no scores available."
        _emit(cfg, "Skipped plot: mean score by model (no scores).")

    # 2) Box plot — only repeated-run cells contribute run-level scores
    model_run_scores: Dict[str, List[float]] = {}
    for c in ds.cells:
        if not c.has_repeated_runs:
            continue
        for s in c.scores_from_runs():
            model_run_scores.setdefault(c.model, []).append(s)
    box_data = {m: v for m, v in model_run_scores.items() if len(v) >= 2}
    if box_data:
        _emit(cfg, "Plot: score distribution boxplot…")
        result.output_paths.extend(
            plot_score_boxplot_by_model(
                box_data,
                out_dir / "score_distribution_boxplot",
                fmt,
                progress=cfg.progress,
            )
        )
    else:
        plot_notes[
            "score_distribution_boxplot"
        ] = "Skipped: need at least one model with two or more run scores."
        _emit(cfg, "Skipped plot: score boxplot (need ≥2 run scores per model).")

    # 3) Heatmaps
    tasks = ds.tasks()
    models = ds.models()
    if tasks and models:
        task_i = {t: i for i, t in enumerate(tasks)}
        model_j = {m: j for j, m in enumerate(models)}

        def _matrix(getter: Callable[[TaskModelCell], float | None]) -> np.ndarray:
            mat = np.full((len(tasks), len(models)), np.nan)
            for c in ds.cells:
                i = task_i.get(c.task_label)
                j = model_j.get(c.model)
                if i is None or j is None:
                    continue
                v = getter(c)
                if v is not None:
                    mat[i, j] = v
            return mat

        succ = _matrix(lambda c: c.success_rate())
        if np.any(~np.isnan(succ)):
            _emit(cfg, "Plot: success rate heatmap…")
            result.output_paths.extend(
                plot_heatmap(
                    tasks,
                    models,
                    succ,
                    "Pipeline success rate",
                    out_dir / "success_rate_heatmap",
                    fmt,
                    progress=cfg.progress,
                )
            )
        lean_m = _matrix(lambda c: c.lean_valid_rate())
        if np.any(~np.isnan(lean_m)):
            _emit(cfg, "Plot: Lean valid rate heatmap…")
            lean_tasks, lean_m = _order_tasks_by_mean_value(list(tasks), lean_m)
            lean_models = _normalize_lean_valid_model_labels(list(models))
            result.output_paths.extend(
                plot_heatmap(
                    lean_tasks,
                    lean_models,
                    lean_m,
                    "Lean valid rate",
                    out_dir / "lean_valid_rate_heatmap",
                    fmt,
                    progress=cfg.progress,
                    text_scale=1.08,
                    cell_scale=0.92,
                )
            )

    # 4) Stacked quality
    models_s = sorted({c.model for c in ds.cells})
    lean_v = np.zeros(len(models_s))
    unit_v = np.zeros(len(models_s))
    prop_v = np.zeros(len(models_s))
    counts = np.zeros(len(models_s))
    idx = {m: i for i, m in enumerate(models_s)}
    missing_comp = False
    for c in ds.cells:
        ql, qu, qp = c.mean_quality_components()
        if ql is None:
            missing_comp = True
            continue
        i = idx[c.model]
        lean_v[i] += ql
        unit_v[i] += qu
        prop_v[i] += qp
        counts[i] += 1
    if np.any(counts > 0):
        with np.errstate(invalid="ignore"):
            lean_v = np.divide(lean_v, counts, out=np.zeros_like(lean_v), where=counts > 0)
            unit_v = np.divide(unit_v, counts, out=np.zeros_like(unit_v), where=counts > 0)
            prop_v = np.divide(prop_v, counts, out=np.zeros_like(prop_v), where=counts > 0)
        _emit(cfg, "Plot: stacked quality composition…")
        stacked_models = _normalize_stacked_quality_model_labels(models_s)
        result.output_paths.extend(
            plot_stacked_quality(
                stacked_models,
                lean_v,
                unit_v,
                prop_v,
                out_dir / "score_composition",
                fmt,
                progress=cfg.progress,
            )
        )
        if missing_comp:
            plot_notes[
                "score_composition"
            ] = "Some runs lack quality_lean/unit/prop fields (older metrics); averaged available cells only."
    else:
        plot_notes["score_composition"] = "Skipped: no quality decomposition in metrics."

    # 4b) Stacked mean timing by model (per-component seconds, averaged over task cells)
    timing_keys: set[str] = set()
    for c in ds.cells:
        timing_keys.update(c.mean_timing_components().keys())
    if timing_keys:
        ordered_timing = order_timing_stack_keys(sorted(timing_keys))
        models_t = sorted({c.model for c in ds.cells})
        idx_t = {m: i for i, m in enumerate(models_t)}
        n_m = len(models_t)
        n_k = len(ordered_timing)
        sums = np.zeros((n_m, n_k))
        counts = np.zeros((n_m, n_k))
        for c in ds.cells:
            parts = c.mean_timing_components()
            if not parts:
                continue
            i = idx_t[c.model]
            for j, k in enumerate(ordered_timing):
                if k in parts:
                    sums[i, j] += parts[k]
                    counts[i, j] += 1.0
        with np.errstate(invalid="ignore"):
            mat_t = np.divide(sums, counts, out=np.zeros_like(sums), where=counts > 0)
        if np.any(mat_t > 0):
            _emit(cfg, "Plot: timing breakdown by model…")
            result.output_paths.extend(
                plot_timing_stacked_by_model(
                    models_t,
                    ordered_timing,
                    mat_t,
                    out_dir / "timing_breakdown_by_model",
                    fmt,
                    progress=cfg.progress,
                )
            )
        else:
            plot_notes["timing_breakdown_by_model"] = "Skipped: timing sub-keys all zero."
    else:
        plot_notes["timing_breakdown_by_model"] = "Skipped: no per-component timing in metrics."

    # 5) Efficiency scatter (mean tokens / time vs mean score), label task+model; color by task
    tok_pts: List[tuple[float, float, str, str]] = []
    time_pts: List[tuple[float, float, str, str]] = []
    for c in ds.cells:
        ms = c.mean_score_value()
        mt = c.mean_tokens()
        me = c.mean_elapsed()
        if ms is None:
            continue
        tl = c.task_label
        lab = f"{tl[:12]}…|{c.model[:10]}" if len(tl) > 12 else f"{tl}|{c.model[:12]}"
        if mt is not None and mt > 0:
            tok_pts.append((float(mt), float(ms), lab, tl))
        if me is not None and me > 0:
            time_pts.append((float(me), float(ms), lab, tl))
    if tok_pts and time_pts:
        _emit(cfg, "Plot: efficiency (tokens + time)…")
        result.output_paths.extend(
            plot_efficiency_combined(
                tok_pts,
                time_pts,
                out_dir / "efficiency_scatter",
                fmt,
                progress=cfg.progress,
            )
        )
    else:
        if tok_pts:
            _emit(cfg, "Plot: efficiency vs tokens…")
            result.output_paths.extend(
                plot_efficiency_scatter(
                    tok_pts,
                    "Mean tokens (total)",
                    "Score vs tokens (per task–model cell)",
                    out_dir / "efficiency_scatter_tokens",
                    fmt,
                    progress=cfg.progress,
                )
            )
        if time_pts:
            _emit(cfg, "Plot: efficiency vs time…")
            result.output_paths.extend(
                plot_efficiency_scatter(
                    time_pts,
                    "Mean elapsed (s)",
                    "Score vs time (per task–model cell)",
                    out_dir / "efficiency_scatter_time",
                    fmt,
                    progress=cfg.progress,
                )
            )
    if not tok_pts and not time_pts:
        plot_notes["efficiency"] = "Skipped: missing token/timing means."

    # 6) Coverage by model
    model_cov: Dict[str, List[float]] = {}
    for c in ds.cells:
        mc = c.mean_coverage()
        if mc is not None:
            model_cov.setdefault(c.model, []).append(mc)
    if model_cov:
        _emit(cfg, "Plot: coverage by model…")
        result.output_paths.extend(
            plot_coverage_by_model(
                model_cov, out_dir / "coverage_comparison", fmt, progress=cfg.progress
            )
        )
    else:
        plot_notes["coverage_comparison"] = "Skipped: no coverage values."
        _emit(cfg, "Skipped plot: coverage (no values).")

    # summary.json
    summary: Dict[str, Any] = {
        "cells": rows,
        "warnings": result.warnings,
        "outputs": [str(p) for p in result.output_paths],
        "plot_notes": plot_notes,
        "aggregation_note": "Mean score by model uses unweighted mean of per-task cell means.",
    }
    json_path = out_dir / "summary.json"
    _emit(cfg, f"Writing {json_path.name}…")
    json_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    result.output_paths.append(json_path)

    # report.md
    lines = [
        "# Benchmark comparison report",
        "",
        f"Cells: {len(ds.cells)}",
        "",
        "## Outputs",
        "",
    ]
    for p in sorted(set(result.output_paths), key=lambda x: x.name):
        lines.append(f"- `{p}`")
    if plot_notes:
        lines.extend(["", "## Plot notes", ""])
        for k, v in plot_notes.items():
            lines.append(f"- **{k}**: {v}")
    lines.extend(
        [
            "",
            "Figures use the Matplotlib Agg backend for headless environments.",
            "",
        ]
    )
    md_path = out_dir / "report.md"
    _emit(cfg, f"Writing {md_path.name}…")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    result.output_paths.append(md_path)

    result.summary = summary

    # Mirror to workspace graphs/ when exactly one cell
    if len(ds.cells) == 1:
        c0 = ds.cells[0]
        if c0.batch_dir:
            gdir = c0.batch_dir / "graphs"
        elif c0.runs:
            gdir = c0.runs[0].batch_dir / "graphs"
        else:
            gdir = None
        if gdir is not None:
            _emit(cfg, f"Mirroring figures to {gdir}…")
            plot_files = [p for p in result.output_paths if p.suffix in {".png", ".svg"}]
            result.output_paths.extend(_mirror_outputs(plot_files, gdir))

    _emit(cfg, "Report generation complete.")
    return result
