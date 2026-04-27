#!/usr/bin/env python3

import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.workspace import BenchmarkWorkspace

workspace_manager = BenchmarkWorkspace(REPO_ROOT / ".cache/aeneas")
loader = PredefinedTaskLoader()
task = loader.resolve("array-access")
workspace = workspace_manager.create("cache", input_type="rust", overwrite=True)
PredefinedTaskLoader.materialize(workspace, task, verification_method="aeneas")
asyncio.run(aeneas_init(workspace, lambda x: print(x)))

proofs_dir = workspace / "proofs"
subprocess.run(["lake", "build"], cwd=proofs_dir, check=True)

source_packages = workspace / "proofs" / ".lake" / "packages"
target_packages = workspace / "packages"

if target_packages.exists():
    shutil.rmtree(target_packages)

shutil.move(str(source_packages), str(target_packages))
subprocess.run(["chown", "-R", "1000", str(target_packages)], check=True)

for child in workspace.iterdir():
    if child == target_packages:
        continue
    if child.is_symlink() or child.is_file():
        child.unlink()
    else:
        shutil.rmtree(child)