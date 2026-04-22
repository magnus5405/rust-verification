"""Discover benchmark batch directories (folders containing ``aggregate.json``).

Avoids blind ``Path.rglob`` across Rust ``target/``, ``.git``, ``node_modules``, etc.
"""

from __future__ import annotations

import os
from pathlib import Path

# Directory names to never descend into (large trees or paths that never hold aggregate.json).
SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        "target",
        ".git",
        "node_modules",
        "__pycache__",
        ".cargo",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".venv",
        "venv",
        "site-packages",
        ".idea",
        ".vscode",
        # Per-run metrics; aggregate.json lives at task/model/, not under results/
        "results",
    }
)

# Layout is typically ``benchmarks/<verification_method>/<task>/<model>/aggregate.json``
# and legacy trees may still use ``benchmarks/<task>/<model>/aggregate.json``.
# Allow a little slack for either layout.
DEFAULT_MAX_SCAN_DEPTH = 6

# For metrics.json walks we must descend into ``results/`` (unlike aggregate discovery).
METRICS_WALK_SKIP_DIRS: frozenset[str] = frozenset(SKIP_DIR_NAMES - {"results"})


def discover_aggregate_batch_dirs(
    root: Path,
    *,
    max_depth: int = DEFAULT_MAX_SCAN_DEPTH,
) -> list[Path]:
    """Return sorted unique directories that directly contain ``aggregate.json``.

    Uses a pruned ``os.walk`` (skips ``target``, ``.git``, ``node_modules``,
    ``results/``, dot-directories, etc.) and does not descend more than
    ``max_depth`` path components below ``root``.
    """
    root = root.expanduser().resolve()
    if not root.is_dir():
        return []

    found: set[Path] = set()
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(dirpath)
        try:
            rel = current.relative_to(root)
        except ValueError:
            continue
        depth = len(rel.parts)

        if "aggregate.json" in filenames:
            found.add(current.resolve())

        if depth >= max_depth:
            dirnames[:] = []
            continue

        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith(".")]

    return sorted(found)


def discover_metrics_json_paths(
    root: Path,
    *,
    max_depth: int = DEFAULT_MAX_SCAN_DEPTH,
) -> list[Path]:
    """Return sorted paths ``.../results/metrics.json`` under ``root``.

    Used for metrics-only workspaces (no aggregate). Uses a pruned ``os.walk``:
    skips ``target``, ``.git``, ``node_modules``, etc., but **does** enter ``results/``
    directories. Same depth limit as aggregate discovery.
    """
    root = root.expanduser().resolve()
    if not root.is_dir():
        return []

    found: set[Path] = set()
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(dirpath)
        try:
            rel = current.relative_to(root)
        except ValueError:
            continue
        depth = len(rel.parts)

        if current.name == "results" and "metrics.json" in filenames:
            found.add((current / "metrics.json").resolve())

        if depth >= max_depth:
            dirnames[:] = []
            continue

        dirnames[:] = [
            d for d in dirnames if d not in METRICS_WALK_SKIP_DIRS and not d.startswith(".")
        ]

    return sorted(found)
