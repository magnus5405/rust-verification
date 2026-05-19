from dataclasses import dataclass, asdict
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import time
from typing import Optional

from src.benchmark.util.ollama_usage import fetch_ollama_usage
from src.benchmark.util.benchmark_list import BENCHMARK_LIST, MODEL_LIST
import asyncio

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
TASKS_CONFIG_PATH = REPO_ROOT / ".project-config" / "benchmark_tasks.json"
MAX_RUNS_PER_TASK = 2

def _get_cmdline_command(task: "BenchmarkTask", benchmark_dir: Path) -> str:
    return f"python -m src benchmark run --sequential --task {task.benchmark} --profile {task.model} --verification-method {task.verification_method} --max-retries 10 --override-directory {benchmark_dir}"

def log_to_file(message: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {message}"
    print(line)
    log_file = REPO_ROOT / ".project-config" / "benchmark_run.log"
    with open(log_file, "a") as f:
        f.write(line + "\n")
        f.close()

@dataclass
class BenchmarkTask:
    benchmark: str
    model: str
    verification_method: str
    finished_runs: int

    @classmethod
    def load_from_json(cls) -> list["BenchmarkTask"]:
        """Load a list of BenchmarkTask from .project-config/benchmark_tasks.json."""
        if not TASKS_CONFIG_PATH.exists():
            return []
        with open(TASKS_CONFIG_PATH, "r") as f:
            data = json.load(f)
        return [cls(**item) for item in data]

    @classmethod
    def save_to_json(cls, tasks: list["BenchmarkTask"]) -> None:
        """Save a list of BenchmarkTask to .project-config/benchmark_tasks.json."""
        TASKS_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        data = [asdict(task) for task in tasks]
        with open(TASKS_CONFIG_PATH, "w") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def generate_initial_tasks(cls) -> list["BenchmarkTask"]:
        """Generate the full cross-product of benchmarks × models × verification methods."""
        benchmarks = [b.strip() for b in BENCHMARK_LIST.strip().splitlines() if b.strip()]
        models = [m.strip() for m in MODEL_LIST.strip().splitlines() if m.strip()]
        verification_methods = ["aeneas"]
        return [
            cls(benchmark=b, model=m, verification_method=v, finished_runs=0)
            for b in benchmarks
            for m in models
            for v in verification_methods
        ]

def stopped_early() -> bool:
    #Check if the file "STOP" exists in the .project-config directory, which signals that the benchmark run should be stopped early.
    stop_file = REPO_ROOT / ".project-config" / "STOP"
    return stop_file.exists()

def fetch_actionable_task(tasks: list[BenchmarkTask]) -> Optional[BenchmarkTask]:
    """Fetch the next actionable task that has not reached max runs.

    Tasks using cloud models (not gemma4 or gpt-oss) should not be run when the session usage
    is above 80%, or the weekly is above 90%, to avoid hitting limits and causing long delays.
    In that case try to find a task with a local model, or return None if none are available.
    """
    usage = asyncio.run(fetch_ollama_usage())
    usage_high = usage.session > 0.80 or usage.weekly > 0.90
    if usage_high:
        log_to_file(f"Cloud usage is high. Ollama session usage: {usage.session:.2%}, weekly usage: {usage.weekly:.2%}. Will prioritize local model tasks.")

    LOCAL_MODEL_SUBSTRINGS = ("GPT-OSS_20B", "gemma4_26B")

    def _is_local(model: str) -> bool:
        lower = model.lower()
        return any(sub in lower for sub in LOCAL_MODEL_SUBSTRINGS)

    # First pass: try to find a task respecting usage limits
    for task in tasks:
        if task.finished_runs >= MAX_RUNS_PER_TASK:
            continue
        if usage_high and not _is_local(task.model):
            continue
        return task

    # If usage is high and no local tasks are available, return None
    return None

def unfinished_tasks_exist(tasks: list[BenchmarkTask], max_runs: int) -> bool:
    """Check if there are any tasks that have not reached max_runs."""
    return any(task.finished_runs < max_runs for task in tasks)

def run_task(task: BenchmarkTask) -> int:
    """Run the given task using its command line and return the exit code."""

    #generate a new benchmark directory for this run in benchmarks/scheduled/{model}/{benchmark}/{verification_method}/run_{run_number}
    benchmark_dir = REPO_ROOT / "benchmarks" / "scheduled" / task.model / task.benchmark / task.verification_method / f"run_{task.finished_runs + 1}"
    
    #delete the directory if it exists
    if benchmark_dir.exists():
        log_to_file(f"Benchmark directory already exists, deleting: {benchmark_dir}")
        shutil.rmtree(benchmark_dir)

    cmd = _get_cmdline_command(task, benchmark_dir)
    log_to_file(f"Running task: {task.benchmark} | {task.model} | {task.verification_method} (finished runs: {task.finished_runs})")
    log_to_file(f"Command: {cmd}")
    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if proc.stdout:
        log_to_file(f"stdout:\n{proc.stdout}")
    if proc.stderr:
        log_to_file(f"stderr:\n{proc.stderr}")
    log_to_file(f"Finished task: {task.benchmark} | {task.model} | {task.verification_method} with exit code {proc.returncode}")
    if proc.returncode != 0:
        log_to_file(f"Task failed: {task.benchmark} | {task.model} | {task.verification_method}.")
        #wipe the benchmark dir
        log_to_file(f"Wiping benchmark directory due to failure: {benchmark_dir}")
        shutil.rmtree(benchmark_dir)
    return proc.returncode

def increment_task_run_count(tasks: list[BenchmarkTask], target_task: BenchmarkTask) -> None:
    """Increment the finished_runs count for the target_task in the tasks list."""
    for task in tasks:
        if (task.benchmark == target_task.benchmark and
            task.model == target_task.model and
            task.verification_method == target_task.verification_method):
            task.finished_runs += 1
            break

def main() -> None:
    # this will raise an exception if we can't get usage, fail fast
    initial_usage = asyncio.run(fetch_ollama_usage())
    log_to_file(f"Ollama session usage: {initial_usage.session:.2%}")
    log_to_file(f"Ollama weekly usage: {initial_usage.weekly:.2%}")
    ollama_up = True

    loaded_tasks: list[BenchmarkTask] = BenchmarkTask.load_from_json()
    log_to_file(f"Loaded {len(loaded_tasks)} tasks from JSON.")

    

    while unfinished_tasks_exist(loaded_tasks, MAX_RUNS_PER_TASK) and not stopped_early() and ollama_up:
        log_to_file(f"Running tasks. Amount of completed tasks: {sum(task.finished_runs for task in loaded_tasks)} / {len(loaded_tasks) * MAX_RUNS_PER_TASK}.")
        #fetch an actionable task
        try:
            task = fetch_actionable_task(loaded_tasks)
        except ValueError:
            #ollama usage failed, probably due to webpage update bricking the parser. abort.
            ollama_up = False
            log_to_file("Failed to fetch Ollama usage, likely due to webpage changes breaking the parser. Aborting scheduled benchmark run.")
            break
        if not task:
            log_to_file("No actionable tasks available, waiting before retrying...")
            time.sleep(600)  # wait 10 minutes before checking again
            log_to_file("Retrying to fetch actionable task...")
            continue
        else:
            stdout = run_task(task)
            if stdout == 0:
                log_to_file(f"Task completed successfully: {task.benchmark} | {task.model} | {task.verification_method}")
                increment_task_run_count(loaded_tasks, task)
                #save the updated tasks to JSON after each run to ensure progress is not lost
                BenchmarkTask.save_to_json(loaded_tasks)
            else:
                log_to_file(f"Task failed with exit code {stdout}: {task.benchmark} | {task.model} | {task.verification_method}")
                # Do not increment the run count on failure, so it can be retried


            
    if stopped_early():
        log_to_file("STOP file detected. Exiting without running any tasks.")
        return

if __name__ == "__main__":
    main()






    