import asyncio
import os
from pathlib import Path
from typing import Any, Coroutine
from src.benchmark.scoring.metrics import V1BenchmarkMetricsCalculator


def regenerate() -> None:
    root = Path("/workspaces/rust-verification/benchmarks/scheduled/")
    #Regenerate metrics.json files from benchmark directories
    #recursively descend into Path, searching for any directories containing metrics/outcome.json
    #for each such directory, read metrics/outcome.json, convert to V1BenchmarkMetrics, and write to metrics.json in the same directory

    models = root.iterdir()

    task_list: list[Path] = []
    for model_dir in models:
        for task_dir in model_dir.iterdir():
            task_absolute = task_dir.resolve() / "aeneas"
            for run_dir in task_absolute.iterdir():
                if run_dir.is_dir() and run_dir.name.startswith("run_"):
                    task_list.append(run_dir)
            

    for dirpath in task_list:
        current = Path(dirpath)
        print(f"Found metrics directory: {current}")


        outcome_path = current / "metrics" / "outcome.json"
        metrics_path = current / "results" / "metrics.json"

        try:
            asyncio.run(V1BenchmarkMetricsCalculator.calculate_and_save(workspace=current))
            print(f"Regenerated {metrics_path} from {outcome_path}")
        except Exception as e:
            print(f"Error processing {current}: {e}")


if __name__ == "__main__":
    regenerate()
    