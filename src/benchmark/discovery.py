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

# Layout: ``benchmarks/<task>/<model>/aggregate.json`` (depth 2). Allow a little slack.
DEFAULT_MAX_SCAN_DEPTH = 6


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

        dirnames[:] = [
            d
            for d in dirnames
            if d not in SKIP_DIR_NAMES and not d.startswith(".")
        ]

    return sorted(found)
