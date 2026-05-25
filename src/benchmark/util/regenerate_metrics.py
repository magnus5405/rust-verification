import asyncio
import os
import json
from pathlib import Path
from typing import Any, Coroutine
from src.benchmark.scoring import metrics
from src.benchmark.scoring.data import CommonBenchmarkDataCalculator
from src.benchmark.scoring.metrics import V1BenchmarkMetrics, V1BenchmarkMetricsCalculator


def regenerate() -> list[Coroutine[Any, Any, None]]:
    root = Path("/workspaces/rust-verification/benchmarks/scheduled/")
    #Regenerate metrics.json files from benchmark directories
    #recursively descend into Path, searching for any directories containing metrics/outcome.json
    #for each such directory, read metrics/outcome.json, convert to V1BenchmarkMetrics, and write to metrics.json in the same directory


    tasks: list[Coroutine[Any, Any, None]] = []

    for dirpath, dirnames, _filenames in os.walk(root):
        current = Path(dirpath)
        if "metrics" in dirnames:
            print(f"Found metrics directory: {current}")


            outcome_path = current / "metrics" / "outcome.json"
            metrics_path = current / "results" / "metrics.json"

            async def task(path: Path) -> Any:
                try:
                    _ = await V1BenchmarkMetricsCalculator.calculate_and_save(workspace=path)
                    print(f"Regenerated {metrics_path} from {outcome_path}")
                except Exception as e:
                    print(f"Error processing {current}: {e}")

            tasks.append(task(current))

    return tasks

if __name__ == "__main__":
    #run the task with a maximum of 10 concurrent tasks, use semaphore to limit concurrency
    semaphore = asyncio.Semaphore(10)
    async def sem_task(task: Coroutine[Any, Any, None]) -> Any:
        async with semaphore:
            return await task

    loop = asyncio.get_event_loop()
    loop.run_until_complete(asyncio.gather(*(sem_task(t) for t in regenerate())))
    