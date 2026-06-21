#!/usr/bin/env python3
"""Dry-run cleanup helper for scheduled benchmark run directories.

This script recursively finds directories named ``run_*`` under a root directory,
then identifies deletion candidates inside each run directory:
- target
- proofs/.lake

By default it only prints candidates and does not delete anything.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import shutil


@dataclass(frozen=True)
class CleanupCandidate:
    """Represents a run directory and cleanup subdirectories to process."""

    run_dir: Path
    target_dir: Path | None
    proofs_lake_dir: Path | None

    @property
    def has_any(self) -> bool:
        return self.target_dir is not None or self.proofs_lake_dir is not None


def find_cleanup_candidates(root: Path) -> list[CleanupCandidate]:
    """Collect cleanup targets for each run_* directory under root."""
    candidates: list[CleanupCandidate] = []

    for run_dir in sorted(p for p in root.rglob("run_*") if p.is_dir()):
        target_dir = run_dir / "target"
        proofs_lake_dir = run_dir / "proofs" / ".lake"

        candidates.append(
            CleanupCandidate(
                run_dir=run_dir,
                target_dir=target_dir if target_dir.is_dir() else None,
                proofs_lake_dir=proofs_lake_dir if proofs_lake_dir.is_dir() else None,
            )
        )

    return candidates


def print_dry_run(candidates: list[CleanupCandidate], root: Path) -> int:
    """Print deletion candidates and return the number of directories found."""
    print(f"Root: {root.resolve()}")

    total_dirs = 0
    relevant = [candidate for candidate in candidates if candidate.has_any]

    if not relevant:
        print("No deletion candidates found.")
        return 0

    for candidate in relevant:
        print(f"run dir: {candidate.run_dir}")
        if candidate.target_dir is not None:
            print(f"  would delete: {candidate.target_dir}")
            total_dirs += 1
        if candidate.proofs_lake_dir is not None:
            print(f"  would delete: {candidate.proofs_lake_dir}")
            total_dirs += 1

    print(f"Total directories that would be deleted: {total_dirs}")
    return total_dirs


def delete_candidates(candidates: list[CleanupCandidate], root: Path) -> int:
    """Delete candidate directories and return number of deleted directories."""
    print(f"Root: {root.resolve()}")

    deleted_dirs = 0
    relevant = [candidate for candidate in candidates if candidate.has_any]

    if not relevant:
        print("No deletion candidates found.")
        return 0

    for candidate in relevant:
        print(f"run dir: {candidate.run_dir}")
        if candidate.target_dir is not None:
            shutil.rmtree(candidate.target_dir)
            print(f"  deleted: {candidate.target_dir}")
            deleted_dirs += 1
        if candidate.proofs_lake_dir is not None:
            shutil.rmtree(candidate.proofs_lake_dir)
            print(f"  deleted: {candidate.proofs_lake_dir}")
            deleted_dirs += 1

    print(f"Total directories deleted: {deleted_dirs}")
    return deleted_dirs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Print target and proofs/.lake cleanup candidates under run_* "
            "directories in benchmarks/scheduled."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("benchmarks/scheduled"),
        help="Root directory to scan (default: benchmarks/scheduled)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete directories. If omitted, runs in dry-run mode.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root

    if not root.exists():
        print(f"Root path does not exist: {root}")
        return 1

    if not root.is_dir():
        print(f"Root path is not a directory: {root}")
        return 1

    candidates = find_cleanup_candidates(root)
    if args.apply:
        delete_candidates(candidates, root)
    else:
        print("Dry run mode. Pass --apply to delete directories.")
        print_dry_run(candidates, root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
