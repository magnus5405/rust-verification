# Quick Start Guide

## Installation

1. Clone the repository:
```bash
git clone https://github.com/magnus5405/rust-verification.git
cd rust-verification
```

2. Install Python dependencies:
```bash
pip install -r requirements.txt
```

## Running Your First Benchmark

Run the example benchmark:

```bash
python scripts/run_benchmark.py \
  --task examples/simple_rust_task.json \
  --output my_results.json
```

This will:
- Load the task definition
- Generate Rust code, tests, specification, and proof
- Run all available validators
- Save results to `my_results.json`

## Understanding the Results

The benchmark produces a JSON file with:

- **artifacts**: Generated code, tests, spec, and proof
- **validation_results**: Results from each validator (passed/failed/skipped)
- **metrics**: Timing and token usage
- **success**: Overall success status

Example result:
```json
{
  "task_id": "simple_sum",
  "model_name": "gpt-4",
  "success": true,
  "total_time": 5.67,
  "validation_results": [
    {
      "validator_name": "cargo_test",
      "status": "passed",
      "execution_time": 2.5
    }
  ]
}
```

## Available Validators

The framework includes validators for:

- **cargo**: Runs `cargo test` on generated code
- **lean**: Checks Lean proofs
- **verus**: Runs Verus verification
- **hax**: Executes Hax translation pipeline
- **aeneas**: Aeneas integration (placeholder)

Validators gracefully skip if their tools are not installed.

## Creating Your Own Tasks

Create a JSON file:

```json
{
  "id": "my_task",
  "problem_statement": "Your problem description here",
  "difficulty": "easy",
  "expected_properties": [
    "Property to verify",
    "Another property"
  ],
  "language": "rust"
}
```

## Command Line Options

```
--model MODEL         AI model to use (default: gpt-4)
--task PATH          Task JSON file (required)
--output PATH        Results output file
--validators LIST    Which validators to run (default: all)
--log-level LEVEL    Logging verbosity
--workspace PATH     Persistent workspace directory
```

## Programmatic Usage

You can also use the framework from Python code:

```python
import asyncio
from src.benchmarks.task_runner import TaskRunner
from src.benchmarks.task_types import BenchmarkTask, Difficulty
from src.copilot.client import CopilotClient
from src.validators.cargo import CargoValidator

async def run():
    task = BenchmarkTask(
        id="my_task",
        problem_statement="Implement a function...",
        difficulty=Difficulty.MEDIUM,
        expected_properties=["correct", "efficient"]
    )
    
    model = CopilotClient(model_name="gpt-4")
    runner = TaskRunner(model=model, validators=[CargoValidator()])
    
    result = await runner.run_task(task)
    print(f"Success: {result.success}")

asyncio.run(run())
```

See `examples/programmatic_usage.py` for more examples.

## Next Steps

1. **Install verification tools**: Install Rust, Lean, Verus, etc. to enable validators
2. **Create custom tasks**: Add your own benchmark tasks in `examples/`
3. **Extend the framework**: Add custom validators or model implementations
4. **Integrate real models**: Replace the placeholder Copilot client with actual SDK calls

## Getting Help

- Check the main [README.md](../README.md) for architecture details
- See [examples/](../examples/) for code samples
- Run tests with `pytest tests/`

## Common Issues

**Issue**: All validators are skipped  
**Solution**: Install the required tools (cargo, lean, verus, etc.)

**Issue**: ModuleNotFoundError  
**Solution**: Run from the repository root and ensure src/ is in your Python path

**Issue**: Placeholder code generation  
**Solution**: This is expected - integrate the actual GitHub Copilot SDK to get real generation
