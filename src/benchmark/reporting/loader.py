"""Discover benchmark directories and load metrics.json / aggregate.json."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from src.benchmark.reporting.models import TaskRunMetrics

from src.benchmark.discovery import (
    SKIP_DIR_NAMES,
    discover_aggregate_batch_dirs,
    discover_metrics_json_paths,
)
from src.benchmark.reporting.models import ReportDataset, TaskModelCell, TaskRun
from src.benchmark.scoring.metrics import V1BenchmarkMetrics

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

def _infer_task_model_from_path(ws: Path) -> tuple[Optional[str], Optional[str]]:
    """If path looks like .../<task_id>/<model_slug>/run_XXX, return (task_id, model_slug)."""
    if not _RUN_DIR_RE.match(ws.name):
        return None, None
    model_slug = ws.parent.name
    task_id = ws.parent.parent.name
    return task_id, model_slug

def _process_run_directory_for_aggregate(run_dir: Path, seen: Set[Path]) -> tuple[Optional[TaskRun], Set[Path], list[str]]:
    #scan a run directory for metrics.json, return TaskRun if found and valid, else None;
    # also return updated seen set and any warnings encountered
    warnings: List[str] = []
    if not run_dir.is_dir():
        return None, seen, warnings
    resolved_run_dir = run_dir.resolve()
    if resolved_run_dir in seen:
        return None, seen, warnings
    metrics_path = run_dir / "results" / "metrics.json"

    m: Optional[V1BenchmarkMetrics] = None
    try:
        m = V1BenchmarkMetrics.from_json_file(metrics_path)
    except Exception as e:
        warnings.append(f"Could not parse metrics: {metrics_path}, Error:{repr(e)}")
    
    run: Optional[TaskRun] = None
    if isinstance(m, V1BenchmarkMetrics):
        run = TaskRun(batch_dir=resolved_run_dir, metrics=TaskRunMetrics.from_v1_metrics(m))
        seen.add(resolved_run_dir)

    return run, seen, warnings

def _cell_from_aggregate(
    batch_dir: Path, data: Dict[str, Any], warnings: List[str]
) -> TaskModelCell:
    task_id = str(data.get("task_id") or "unknown")
    model = str(data.get("model") or "unknown")
    input_type = str(data.get("input_type") or "rust_code")
    runs: list[TaskRun] = []
    seen: Set[Path] = set()

    for ref in data.get("run_references") or []:
        if not isinstance(ref, dict):
            continue
        run_dir = ref.get("run_dir")
        if isinstance(run_dir, Path):
            run, seen, new_warnings = _process_run_directory_for_aggregate(run_dir, seen)
            warnings.extend(new_warnings)
            runs.append(run) if run else None

    for run_dir in sorted(batch_dir.glob("run_*")):
        run, seen, new_warnings = _process_run_directory_for_aggregate(run_dir, seen)
        warnings.extend(new_warnings)
        runs.append(run) if run else None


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

    m = V1BenchmarkMetrics.from_json_file(mp)

    if not mp.is_file() or m is None:
        return None


    meta = m.meta
    task_id = meta.task_id
    if task_id == "":
        inferred_task, _ = _infer_task_model_from_path(ws)
        task_id = inferred_task or meta.benchmark_name

    model = meta.model
    if model == "":
        _, inferred_model = _infer_task_model_from_path(ws)
        model = inferred_model or "unknown"

    input_type = meta.input_type

    run = TaskRun(batch_dir=ws.resolve(), metrics=TaskRunMetrics.from_v1_metrics(m))

    return TaskModelCell(
        task_id=task_id,
        model=model,
        input_type=input_type,
        batch_dir=None,
        aggregate=None,
        runs=[run],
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


def _workspace_slug_for_report(c: TaskModelCell, slug_root: Optional[Path]) -> str:
    """Short path used to disambiguate cells that share the same task_id+model."""
    ref: Optional[Path] = None
    if c.batch_dir:
        ref = c.batch_dir.resolve()
    elif c.runs:
        ref = c.runs[0].batch_dir.resolve()
    if ref is None:
        return "unknown"
    if slug_root is not None:
        root_r = slug_root.resolve()
        try:
            rel = ref.relative_to(root_r)
            return str(rel).replace("\\", "/")
        except ValueError:
            pass
    parts = ref.parts
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return parts[-1]


def _workspace_paths_for_cell(c: TaskModelCell) -> Set[Path]:
    out: Set[Path] = set()
    if c.batch_dir:
        out.add(c.batch_dir.resolve())
    for run in c.runs:
        out.add(run.batch_dir.resolve())
    return out


def _already_covers_workspace(cells: List[TaskModelCell], ws: Path) -> bool:
    wsr = ws.resolve()
    for c in cells:
        if wsr in _workspace_paths_for_cell(c):
            return True
    return False


def _apply_report_task_disambiguation(
    cells: List[TaskModelCell], slug_root: Optional[Path]
) -> None:
    """Set :attr:`TaskModelCell.report_task_id` when several cells share task_id+model."""
    groups: Dict[Tuple[str, str], List[TaskModelCell]] = defaultdict(list)
    for c in cells:
        groups[(c.task_id, c.model)].append(c)
    for (_tid, _mod), group in groups.items():
        if len(group) <= 1:
            continue
        for c in group:
            slug = _workspace_slug_for_report(c, slug_root)
            c.report_task_id = f"{c.task_id} [{slug}]"


def _ingest_top_level_metrics_only_workspaces(
    root: Path,
    cells: List[TaskModelCell],
    claimed_run_dirs: Set[Path],
    warnings: List[str],
    ingest_cell: Callable[[TaskModelCell], None],
) -> None:
    """Pick up direct children of *root* with results/metrics.json but no aggregate (standalone runs)."""
    try:
        children = sorted(root.iterdir())
    except OSError:
        return
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in SKIP_DIR_NAMES:
            continue
        met = child / "results" / "metrics.json"
        agg = child / "aggregate.json"
        if not met.is_file() or agg.is_file():
            continue
        ws = child.resolve()
        if ws in claimed_run_dirs or _already_covers_workspace(cells, ws):
            continue
        cell = _cell_from_single_workspace(ws, warnings)
        if cell:
            ingest_cell(cell)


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
    entire_benchmarks_tree: bool = False,
) -> ReportDataset:
    """Load and normalize cells from one or more filesystem roots."""
    tf = {x.strip() for x in (task_filters or []) if x.strip()}
    mf = {x.strip() for x in (model_filters or []) if x.strip()}
    dataset = ReportDataset(cells=[], warnings=[])
    cells: List[TaskModelCell] = []
    claimed_run_dirs: Set[Path] = set()

    def ingest_cell(cell: TaskModelCell) -> None:
        for run in cell.runs:
            claimed_run_dirs.add(run.batch_dir.resolve())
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

        if entire_benchmarks_tree:
            _p("  Including top-level standalone workspaces (metrics, no aggregate)…")
            _ingest_top_level_metrics_only_workspaces(
                root, cells, claimed_run_dirs, dataset.warnings, ingest_cell
            )

        _p(f"  … +{len(cells) - cells_before} cells from this tree (running total {len(cells)}).")

    slug_root = roots[0].resolve() if len(roots) == 1 else None
    _apply_report_task_disambiguation(cells, slug_root)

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
