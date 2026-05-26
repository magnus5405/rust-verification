import asyncio
import os
from pathlib import Path
from typing import Any, Coroutine
from src.benchmark.aggregate import aggregate_batch, write_aggregate_json
from src.benchmark.scoring.metrics import V1BenchmarkMetrics, V1BenchmarkMetricsCalculator
import datetime

def _aggregate_written_in_last_10_minutes(aggregate_path: Path) -> bool:
    if not aggregate_path.is_file():
        return False
    try:
        mtime = aggregate_path.stat().st_mtime
    except OSError:
        return False
    now = datetime.datetime.now().timestamp()
    return (now - mtime) < 10 * 60

def regenerate() -> None:
    root = Path("/workspaces/rust-verification/benchmarks/scheduled/")
    #Regenerate metrics.json files from benchmark directories
    #recursively descend into Path, searching for any directories containing metrics/outcome.json
    #for each such directory, read metrics/outcome.json, convert to V1BenchmarkMetrics, and write to metrics.json in the same directory

    models = root.iterdir()

    task_list: list[Path] = []
    for model_dir in models:
        for task_dir in model_dir.iterdir():
            task_absolute = task_dir.resolve()
            task_list.append(task_absolute / "aeneas")


    for dirpath in task_list:
        current = Path(dirpath)
        
        print(f"aggregate run directory: {current}")

        try:
            v1 = V1BenchmarkMetrics.from_json_file(current / "run_1" /"results" / "metrics.json")
            assert v1 is not None
            model = v1.meta.model

            agg = aggregate_batch(
                task_id=current.parent.name,
                model=model,
                input_type="rust_code",
                batch_dir=current,
                run_dirs=[d for d in current.iterdir() if d.is_dir() and d.name.startswith("run_")],
            )
            write_aggregate_json(batch_dir=current, payload=agg)
            print(f"Regenerated {current / 'aggregate.json'} from {current}")
        except Exception as e:
            print(f"Error processing {current}: {e}")


if __name__ == "__main__":
    #run the task with a maximum of 10 concurrent tasks, use semaphore to limit concurrency
    regenerate()
    