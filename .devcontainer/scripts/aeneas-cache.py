#!/usr/bin/env python3

import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

print("[aeneas-cache] Preparing Aeneas Lake package cache ...")

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.benchmark.aeneas_util import (
    AENEAS_LAKE_CACHE_ROOT,
    AENEAS_LAKE_PACKAGES_CACHE,
    aeneas_init,
)
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.workspace import BenchmarkWorkspace

# Lake creates a large tree of package/build files. Use container-local storage
# so Docker Desktop for Windows does not have to translate every write.
workspace_manager = BenchmarkWorkspace(AENEAS_LAKE_CACHE_ROOT / "workspace")
loader = PredefinedTaskLoader()
task = loader.resolve("array-access")
workspace = workspace_manager.create("cache", input_type="rust", overwrite=True)
PredefinedTaskLoader.materialize(workspace, task, verification_method="aeneas")
asyncio.run(aeneas_init(workspace, lambda x: print(x)))

proofs_dir = workspace / "proofs"
subprocess.run(["lake", "build"], cwd=proofs_dir, check=True)

source_packages = workspace / "proofs" / ".lake" / "packages"
target_packages = AENEAS_LAKE_PACKAGES_CACHE

target_packages.parent.mkdir(parents=True, exist_ok=True)
if target_packages.is_symlink() or target_packages.is_file():
    target_packages.unlink()
elif target_packages.exists():
    shutil.rmtree(target_packages)

shutil.move(str(source_packages), str(target_packages))
subprocess.run(["chown", "-R", "1000", str(target_packages)], check=True)

shutil.rmtree(workspace)

print("[aeneas-cache] Done. Aeneas Lake package cache is ready at {}".format(target_packages))