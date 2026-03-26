"""Matplotlib plot helpers (Agg backend for headless/CI)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Literal, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

FormatKind = Literal["png", "svg", "both"]


def _save_fig(
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    out: List[Path] = []
    path_base.parent.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(f"  Saving figure {path_base.name} ({fmt})…")
    if fmt in ("png", "both"):
        p = path_base.with_suffix(".png")
        plt.savefig(p, dpi=150, bbox_inches="tight")
        out.append(p)
    if fmt in ("svg", "both"):
        p = path_base.with_suffix(".svg")
        plt.savefig(p, bbox_inches="tight")
        out.append(p)
    plt.close()
    return out


def plot_mean_score_by_model(
    model_to_scores: Dict[str, List[float]],
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Bar chart: mean of per-cell scores per model (each value is one task's mean)."""
    models = sorted(model_to_scores.keys())
    means = [float(np.mean(model_to_scores[m])) if model_to_scores[m] else 0.0 for m in models]
    fig, ax = plt.subplots(figsize=(max(6, len(models) * 0.8), 4))
    x = np.arange(len(models))
    ax.bar(x, means, color="steelblue")
    ax.set_ylabel("Mean score (avg across tasks)")
    ax.set_title("Mean final score by model")
    ax.set_xticks(x, list(models), rotation=35, ha="right")
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_score_boxplot_by_model(
    model_to_run_scores: Dict[str, List[float]],
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Box plot of per-run scores (repeated runs only)."""
    models = sorted(model_to_run_scores.keys())
    data = [model_to_run_scores[m] for m in models]
    fig, ax = plt.subplots(figsize=(max(6, len(models) * 0.9), 4.5))
    ax.boxplot(data, tick_labels=models)
    ax.set_ylabel("Score")
    ax.set_title("Score distribution by model (repeated runs)")
    ax.tick_params(axis="x", rotation=35)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_heatmap(
    tasks: Sequence[str],
    models: Sequence[str],
    matrix: np.ndarray,
    title: str,
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    fig, ax = plt.subplots(figsize=(max(6, len(models) * 0.6), max(4, len(tasks) * 0.45)))
    cmap = plt.colormaps["viridis"].copy()
    cmap.set_bad(color=(0.9, 0.9, 0.9, 1.0))
    data = np.ma.masked_invalid(matrix)
    im = ax.imshow(data, aspect="auto", vmin=0.0, vmax=1.0, cmap=cmap)
    ax.set_xticks(range(len(models)), labels=list(models), rotation=35, ha="right")
    ax.set_yticks(range(len(tasks)), labels=list(tasks))
    ax.set_title(title)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_stacked_quality(
    models: Sequence[str],
    lean: np.ndarray,
    unit: np.ndarray,
    prop: np.ndarray,
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    x = np.arange(len(models))
    fig, ax = plt.subplots(figsize=(max(6, len(models) * 0.8), 4.5))
    ax.bar(x, lean, label="Lean", color="#2ca02c")
    ax.bar(x, unit, bottom=lean, label="Unit tests × cov", color="#1f77b4")
    ax.bar(x, prop, bottom=lean + unit, label="Prop tests × cov", color="#ff7f0e")
    ax.set_xticks(x, labels=list(models), rotation=35, ha="right")
    ax.set_ylabel("Mean quality components")
    ax.set_title("Stacked quality composition (mean across runs)")
    ax.legend(loc="upper right")
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_efficiency_scatter(
    points: Sequence[Tuple[float, float, str]],
    xlabel: str,
    title: str,
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """points: (x, score, label) per cell."""
    fig, ax = plt.subplots(figsize=(6.5, 5))
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    labels = [p[2] for p in points]
    ax.scatter(xs, ys, alpha=0.75)
    for x, y, lab in zip(xs, ys, labels):
        ax.annotate(lab, (x, y), fontsize=7, alpha=0.85)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Mean score")
    ax.set_title(title)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_efficiency_combined(
    tok_pts: Sequence[Tuple[float, float, str]],
    time_pts: Sequence[Tuple[float, float, str]],
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Two-panel score vs tokens and score vs time."""
    fig, (ax0, ax1) = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, pts, xlab in (
        (ax0, tok_pts, "Mean tokens"),
        (ax1, time_pts, "Mean elapsed (s)"),
    ):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        labs = [p[2] for p in pts]
        ax.scatter(xs, ys, alpha=0.75)
        for x, y, lab in zip(xs, ys, labs):
            ax.annotate(lab, (x, y), fontsize=6, alpha=0.85)
        ax.set_xlabel(xlab)
        ax.set_ylabel("Mean score")
    ax0.set_title("Score vs tokens")
    ax1.set_title("Score vs time")
    fig.suptitle("Efficiency (per task–model cell)", y=1.02)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_coverage_by_model(
    model_to_coverages: Dict[str, List[float]],
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    models = sorted(model_to_coverages.keys())
    means = [
        float(np.mean(model_to_coverages[m])) if model_to_coverages[m] else 0.0 for m in models
    ]
    fig, ax = plt.subplots(figsize=(max(6, len(models) * 0.8), 4))
    x = np.arange(len(models))
    ax.bar(x, means, color="#9467bd")
    ax.set_ylabel("Mean coverage")
    ax.set_ylim(0, 1.05)
    ax.set_title("Coverage by model (mean across loaded cells)")
    ax.set_xticks(x, list(models), rotation=35, ha="right")
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)
