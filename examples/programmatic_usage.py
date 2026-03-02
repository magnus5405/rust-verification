"""Example of using the benchmark framework programmatically."""

import asyncio
import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.benchmarks.task_runner import TaskRunner
from src.benchmarks.task_types import BenchmarkTask, Difficulty
from src.copilot.client import CopilotClient
from src.utils.logging import setup_logging
from src.validators.cargo import CargoValidator
from src.validators.lean import LeanValidator


async def run_simple_benchmark():
    """Run a simple benchmark programmatically."""
    # Setup logging
    setup_logging(level="INFO")
    
    # Create a task
    task = BenchmarkTask(
        id="programmatic_example",
        problem_statement="Implement a function that checks if a number is prime.",
        difficulty=Difficulty.MEDIUM,
        expected_properties=[
            "Returns true for prime numbers",
            "Returns false for composite numbers",
            "Handles edge cases (0, 1, negative numbers)",
        ],
        language="rust",
        metadata={"source": "programmatic"},
    )
    
    # Initialize model
    model = CopilotClient(model_name="gpt-4")
    
    # Choose validators
    validators = [
        CargoValidator(),
        LeanValidator(),
    ]
    
    # Create task runner
    runner = TaskRunner(
        model=model,
        validators=validators,
    )
    
    # Run the benchmark
    print("Running benchmark...")
    result = await runner.run_task(task)
    
    # Display results
    print("\n" + "=" * 60)
    print("BENCHMARK RESULTS")
    print("=" * 60)
    print(f"Task: {result.task_id}")
    print(f"Model: {result.model_name}")
    print(f"Success: {result.success}")
    print(f"Total time: {result.total_time:.2f}s")
    print(f"Generation time: {result.artifacts.generation_time:.2f}s")
    
    print("\nValidation Results:")
    for vr in result.validation_results:
        status_symbol = "✓" if vr.status.value == "passed" else "✗"
        print(f"  {status_symbol} {vr.validator_name}: {vr.status.value}")
    
    print("\nGenerated Code Preview:")
    print("-" * 60)
    print(result.artifacts.rust_implementation[:200] + "...")
    
    # Save to file
    output_path = Path("programmatic_result.json")
    with open(output_path, "w") as f:
        json.dump(result.to_dict(), f, indent=2)
    
    print(f"\nFull results saved to: {output_path}")
    print("=" * 60)


async def run_multiple_benchmarks():
    """Example of running multiple benchmarks in sequence."""
    tasks = [
        BenchmarkTask(
            id=f"task_{i}",
            problem_statement=f"Problem {i}",
            difficulty=Difficulty.EASY,
            expected_properties=["works"],
        )
        for i in range(3)
    ]
    
    model = CopilotClient()
    runner = TaskRunner(model=model, validators=[])
    
    results = []
    for task in tasks:
        print(f"Running {task.id}...")
        result = await runner.run_task(task)
        results.append(result)
    
    print(f"\nCompleted {len(results)} benchmarks")
    success_count = sum(1 for r in results if r.success)
    print(f"Success rate: {success_count}/{len(results)}")
    
    return results


if __name__ == "__main__":
    print("Example 1: Simple benchmark")
    print("-" * 60)
    asyncio.run(run_simple_benchmark())
    
    print("\n\nExample 2: Multiple benchmarks")
    print("-" * 60)
    asyncio.run(run_multiple_benchmarks())
