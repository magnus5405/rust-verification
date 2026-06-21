"""Matplotlib plot helpers (Agg backend for headless/CI)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

FormatKind = Literal["png", "svg", "both"]

# Stacked timing bars: logical order (unknown keys are appended sorted).
TIMING_STACK_KEYS_ORDER: List[str] = [
    "elapsed_seconds_llm_turn",
    "elapsed_seconds_read",
    "elapsed_seconds_build_initial",
    "elapsed_seconds_build_annotated",
    "elapsed_seconds_generate_tests",
    "elapsed_seconds_test",
    "elapsed_seconds_hax_annotation",
    "elapsed_seconds_hax_translation",
    "elapsed_seconds_lake_build",
    "elapsed_seconds_coverage",
]


def order_timing_stack_keys(keys: Sequence[str]) -> List[str]:
    """Stable order for timing component keys (pipeline-ish order, extras last)."""
    s = set(keys)
    out = [k for k in TIMING_STACK_KEYS_ORDER if k in s]
    rest = sorted(k for k in s if k not in set(out))
    return out + rest


def timing_key_caption(key: str) -> str:
    """Short label for legend (e.g. ``elapsed_seconds_llm_turn`` → ``llm turn``)."""
    if key.startswith("elapsed_seconds_"):
        key = key[len("elapsed_seconds_") :]
    return key.replace("_", " ")


def _scatter_efficiency_by_task(
    ax: Any,
    points: Sequence[Tuple[float, float, str, str]],
    *,
    xlabel: str,
    title: Optional[str] = None,
    task_to_color: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
) -> None:
    """points: (x, mean score, annotation, task_label)."""
    tasks = sorted({p[3] for p in points})
    if not tasks:
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Mean score")
        if title:
            ax.set_title(title)
        return
    cmap = plt.colormaps["tab20"]
    if task_to_color is None:
        task_to_color = {t: cmap(i % 20 / 20.0) for i, t in enumerate(tasks)}
    for t in tasks:
        if t not in task_to_color:
            continue
        pts = [p for p in points if p[3] == t]
        ax.scatter(
            [p[0] for p in pts],
            [p[1] for p in pts],
            color=task_to_color[t],
            alpha=0.85,
            label=(t[:48] + "…") if len(t) > 48 else t,
            edgecolors="white",
            linewidths=0.35,
        )
    for x, y, lab, _ in points:
        ax.annotate(lab, (x, y), fontsize=6, alpha=0.88)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Mean score")
    if title:
        ax.set_title(title)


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
    text_scale: float = 0.7,
    cell_scale: float = 0.7,
) -> List[Path]:
    fig, ax = plt.subplots(
        figsize=(
            len(models) * 0.44 * cell_scale,
            len(tasks) * 0.25 * cell_scale,
        )
    )

    colors = ['#cc2222',  # bright red
          '#eeee00',  # bright yellow
          '#22cc22']  # bright green

    cmap = mcolors.LinearSegmentedColormap.from_list(
        'RedYellowGreen', colors, N=256  # N is optional; 256 is the default
    )

    data = np.ma.masked_invalid(matrix)
    im = ax.imshow(data, aspect="auto", vmin=0.0, vmax=1.0, cmap=cmap)
    ax.set_xticks(range(len(models)), labels=list(models), rotation=35, ha="right")
    ax.set_yticks(range(len(tasks)), labels=list(tasks))
    ax.set_title(title, fontsize=12 * text_scale)
    ax.tick_params(axis="both", labelsize=10 * text_scale)
    colorbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    colorbar.ax.tick_params(labelsize=10 * text_scale)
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
    fig, ax = plt.subplots(figsize=(max(6.5, len(models) * 0.9), 4.0))
    ax.bar(x, lean, label="Lean", color="#2ca02c")
    ax.bar(x, unit, bottom=lean, label="Unit tests × cov", color="#1f77b4")
    ax.bar(x, prop, bottom=lean + unit, label="Prop tests × cov", color="#ff7f0e")
    ax.set_xticks(x, labels=list(models), rotation=35, ha="right")
    ax.set_yticks([0.0, 0.25, 0.5, 0.75, 1.0])
    ax.minorticks_off()
    ax.set_ylabel("Mean quality components", fontsize=11)
    ax.set_title("Stacked quality composition (mean across runs)", fontsize=13)
    ax.tick_params(axis="both", labelsize=10)
    ax.legend(loc="upper right", fontsize=10)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_timing_stacked_by_model(
    models: Sequence[str],
    component_keys: Sequence[str],
    values: np.ndarray,
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Stacked bar: *values* shape (len(models), len(component_keys)), mean seconds per segment."""
    n_m = len(models)
    n_k = len(component_keys)
    if n_m == 0 or n_k == 0:
        return []
    if values.shape != (n_m, n_k):
        raise ValueError(f"values shape {values.shape} != ({n_m}, {n_k})")
    x = np.arange(n_m)
    fig, ax = plt.subplots(figsize=(max(6, n_m * 0.85), 5.0))
    cmap = plt.colormaps["tab20"]
    bottoms = np.zeros(n_m)
    captions = [timing_key_caption(k) for k in component_keys]
    for j in range(n_k):
        seg = values[:, j]
        if not np.any(seg > 0):
            continue
        ax.bar(
            x,
            seg,
            bottom=bottoms,
            label=captions[j],
            color=cmap(j % 20 / 20.0),
        )
        bottoms += seg
    ax.set_xticks(x, labels=list(models), rotation=35, ha="right")
    ax.set_ylabel("Mean seconds (stacked)")
    ax.set_title("Mean timing breakdown by model (avg across task cells)")
    ax.legend(loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=8)
    fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_efficiency_scatter(
    points: Sequence[Tuple[float, float, str, str]],
    xlabel: str,
    title: str,
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """points: (x, score, annotation, task_label) per cell; dots colored by task."""
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    _scatter_efficiency_by_task(ax, points, xlabel=xlabel, title=title)
    if sorted({p[3] for p in points}):
        ax.legend(
            loc="center left",
            bbox_to_anchor=(1.02, 0.5),
            fontsize=7,
            framealpha=0.92,
        )
        fig.tight_layout(rect=(0, 0, 0.78, 1))
    else:
        fig.tight_layout()
    return _save_fig(path_base, fmt, progress=progress)


def plot_efficiency_combined(
    tok_pts: Sequence[Tuple[float, float, str, str]],
    time_pts: Sequence[Tuple[float, float, str, str]],
    path_base: Path,
    fmt: FormatKind,
    progress: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Two-panel score vs tokens and score vs time; colors match by task name."""
    cmap = plt.colormaps["tab20"]
    all_tasks = sorted({p[3] for p in tok_pts} | {p[3] for p in time_pts})
    shared_colors = {t: cmap(i % 20 / 20.0) for i, t in enumerate(all_tasks)}

    fig, (ax0, ax1) = plt.subplots(1, 2, figsize=(12.5, 5.0))
    _scatter_efficiency_by_task(
        ax0, tok_pts, xlabel="Mean tokens", title="Score vs tokens", task_to_color=shared_colors
    )
    _scatter_efficiency_by_task(
        ax1, time_pts, xlabel="Mean elapsed (s)", title="Score vs time", task_to_color=shared_colors
    )
    fig.suptitle("Efficiency (per task–model cell)", y=1.02)
    handles = [
        ax0.scatter(
            [],
            [],
            color=shared_colors[t],
            alpha=0.85,
            edgecolors="white",
            linewidths=0.35,
            label=t,
        )
        for t in all_tasks
    ]
    fig.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        fontsize=7,
        framealpha=0.92,
        title="Task",
    )
    fig.tight_layout(rect=(0, 0, 0.82, 0.96))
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
