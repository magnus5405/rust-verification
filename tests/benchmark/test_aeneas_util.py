import asyncio
from pathlib import Path

from src.benchmark.aeneas_util import _copy_cached_aeneas_packages

from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.workspace import BENCHMARKS_ROOT, BenchmarkWorkspace
from pathlib import Path


def test_copy_cached_aeneas_packages(tmp_path: Path) -> None:
    _copy_cached_aeneas_packages(tmp_path, lambda x: print(x))

    assert (tmp_path / "proofs" / ".lake" / "packages").exists()

def test_aeneas_init_copies_cached_packages(tmp_path: Path) -> None:
    workspace_manager = BenchmarkWorkspace(Path(tmp_path))
    workspace = workspace_manager.create("Run1", input_type="rust")
    asyncio.run(aeneas_init(workspace, lambda x: print(x)))

    assert (workspace / "proofs" / ".lake" / "packages").exists()