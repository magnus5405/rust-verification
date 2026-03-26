"""Discover benchmark directories and load metrics.json / aggregate.json."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from src.benchmark.discovery import discover_aggregate_batch_dirs, discover_metrics_json_paths
from src.benchmark.reporting.models import ReportDataset, TaskModelCell

_RUN_DIR_RE = re.compile(r"^run_\d{3}$")


def _load_json(path: Path) -> Optional[Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _load_metrics(metrics_path: Path) -> Optional[Dict[str, Any]]:
    raw = _load_json(metrics_path)
    if isinstance(raw, dict):
        return raw
    return None


def _infer_task_model_from_path(ws: Path) -> tuple[Optional[str], Optional[str]]:
    """If path looks like .../<task_id>/<model_slug>/run_XXX, return (task_id, model_slug)."""
    if not _RUN_DIR_RE.match(ws.name):
        return None, None
    model_slug = ws.parent.name
    task_id = ws.parent.parent.name
    return task_id, model_slug


def _cell_from_aggregate(
    batch_dir: Path, data: Dict[str, Any], warnings: List[str]
) -> TaskModelCell:
    task_id = str(data.get("task_id") or "unknown")
    model = str(data.get("model") or "unknown")
    input_type = str(data.get("input_type") or "rust_code")
    runs: List[tuple[Path, Optional[Dict[str, Any]]]] = []
    seen: Set[Path] = set()

    for ref in data.get("run_references") or []:
        if not isinstance(ref, dict):
            continue
        rd = ref.get("run_dir")
        if not rd:
            continue
        p = Path(str(rd)).resolve()
        mp = p / "results" / "metrics.json"
        m = _load_metrics(mp)
        if m is None:
            mpath = ref.get("metrics_path")
            if mpath:
                m = _load_metrics(Path(str(mpath)))
        if m is None and mp.is_file():
            warnings.append(f"Could not parse metrics: {mp}")
        runs.append((p, m))
        seen.add(p)

    for p in sorted(batch_dir.glob("run_*")):
        if not p.is_dir():
            continue
        pr = p.resolve()
        if pr in seen:
            continue
        mp = p / "results" / "metrics.json"
        m = _load_metrics(mp) if mp.is_file() else None
        if mp.is_file() and m is None:
            warnings.append(f"Could not parse metrics: {mp}")
        runs.append((pr, m))
        seen.add(pr)

    return TaskModelCell(
        task_id=task_id,
        model=model,
        input_type=input_type,
        batch_dir=batch_dir.resolve(),
        aggregate=data,
        runs=runs,
    )


def _cell_from_single_workspace(ws: Path, warnings: List[str]) -> Optional[TaskModelCell]:
    mp = ws / "results" / "metrics.json"
    m = _load_metrics(mp)
    if not m:
        if mp.is_file():
            warnings.append(f"Could not parse metrics: {mp}")
        return None

    meta = m.get("meta") or {}
    task_id = meta.get("task_id")
    if task_id is None or task_id == "":
        inferred_task, _ = _infer_task_model_from_path(ws)
        task_id = inferred_task or str(meta.get("benchmark_name") or "unknown")
    else:
        task_id = str(task_id)

    model = meta.get("model") or m.get("model")
    if model is None or model == "":
        _, inferred_model = _infer_task_model_from_path(ws)
        model = inferred_model or "unknown"
    else:
        model = str(model)

    input_type = str(meta.get("input_type") or "rust_code")

    return TaskModelCell(
        task_id=task_id,
        model=model,
        input_type=input_type,
        batch_dir=None,
        aggregate=None,
        runs=[(ws.resolve(), m)],
    )


def _model_filter_matches(filters: Set[str], model: str) -> bool:
    if not filters:
        return True
    m_low = model.lower().strip()
    for f in filters:
        fl = f.lower().strip()
        if fl == m_low or fl in m_low or m_low in fl:
            return True
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", model.strip()).strip("_").lower()
        if fl == slug:
            return True
    return False


def _task_filter_matches(filters: Set[str], task_id: str) -> bool:
    if not filters:
        return True
    t = task_id.strip().lower()
    return any(f.strip().lower() == t for f in filters)


def load_report_dataset(
    roots: List[Path],
    *,
    task_filters: Optional[List[str]] = None,
    model_filters: Optional[List[str]] = None,
    progress: Optional[Callable[[str], None]] = None,
) -> ReportDataset:
    """Load and normalize cells from one or more filesystem roots."""
    tf = {x.strip() for x in (task_filters or []) if x.strip()}
    mf = {x.strip() for x in (model_filters or []) if x.strip()}
    dataset = ReportDataset()
    cells: List[TaskModelCell] = []
    claimed_run_dirs: Set[Path] = set()

    def ingest_cell(cell: TaskModelCell) -> None:
        for p, _ in cell.runs:
            claimed_run_dirs.add(p.resolve())
        cells.append(cell)

    def _p(msg: str) -> None:
        if progress:
            progress(msg)

    for root in roots:
        root = root.expanduser().resolve()
        cells_before = len(cells)
        if not root.exists():
            dataset.warnings.append(f"Path does not exist: {root}")
            _p(f"Skip missing path: {root}")
            continue
        if not root.is_dir():
            dataset.warnings.append(f"Not a directory: {root}")
            _p(f"Skip (not a directory): {root}")
            continue

        _p(f"Reading {root} …")

        agg = root / "aggregate.json"
        met = root / "results" / "metrics.json"

        if agg.is_file():
            data = _load_json(agg)
            if not isinstance(data, dict):
                dataset.warnings.append(f"Invalid aggregate.json: {agg}")
            else:
                ingest_cell(_cell_from_aggregate(root, data, dataset.warnings))
                _p(f"  Loaded root aggregate.json (+{len(cells) - cells_before} cells).")
            continue

        if met.is_file():
            cell = _cell_from_single_workspace(root, dataset.warnings)
            if cell:
                ingest_cell(cell)
            _p(f"  Loaded root metrics ({len(cells) - cells_before} new cells).")
            continue

        _p("  Scanning for aggregate batches (skipping target/.git/node_modules/results/)…")
        batch_dirs = discover_aggregate_batch_dirs(root)
        bd = len(batch_dirs)
        _p(f"  Found {bd} batch {'directory' if bd == 1 else 'directories'} with aggregate.json.")
        for batch_dir in sorted(batch_dirs):
            ap = batch_dir / "aggregate.json"
            if not ap.is_file():
                continue
            data = _load_json(ap)
            if not isinstance(data, dict):
                dataset.warnings.append(f"Invalid aggregate.json: {ap}")
                continue
            ingest_cell(_cell_from_aggregate(batch_dir.resolve(), data, dataset.warnings))

        _p("  Scanning for extra metrics-only workspaces (pruned walk, results/metrics.json)…")
        for mp in discover_metrics_json_paths(root):
            ws = mp.parent.parent.resolve()
            if ws in claimed_run_dirs:
                continue
            cell = _cell_from_single_workspace(ws, dataset.warnings)
            if cell:
                ingest_cell(cell)

        _p(f"  … +{len(cells) - cells_before} cells from this tree (running total {len(cells)}).")

    _p(f"Applying task/model filters ({len(cells)} raw cells)…")

    for cell in cells:
        if not _task_filter_matches(tf, cell.task_id):
            continue
        if not _model_filter_matches(mf, cell.model):
            continue
        dataset.cells.append(cell)

    if not dataset.cells and cells:
        dataset.warnings.append("All cells filtered out by --tasks / --models.")

    _p(f"Dataset ready: {len(dataset.cells)} cells (from {len(cells)} raw).")

    return dataset
