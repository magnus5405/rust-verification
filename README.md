# Rust Verification Benchmark Framework

A Python toolkit for running Rust verification benchmarks through GitHub Copilot, with a single launcher TUI for both benchmark execution and Copilot model configuration.

## Credit

This project builds on the excellent work of the following languages, tools, and verification frameworks:

- **Rust** – https://www.rust-lang.org  
  Systems programming language focused on safety, concurrency, and performance.

- **Cargo** – https://doc.rust-lang.org/cargo  
  Rust’s package manager and build system.

- **Lean** – https://lean-lang.org  
  A theorem prover and programming language for formal mathematics and verification.

- **Lake** – https://github.com/leanprover/lake  
  The Lean 4 build system and package manager.

- ~~**Verus** – https://verus-lang.github.io/verus/guide/~~ <br>
  ~~A verification tool for Rust that allows proving correctness properties of Rust programs.~~

- **hax** – https://hax.cryspen.com  
  A verification toolchain translating Rust programs to multiple proof backends.

- ~~**Aeneas** – https://github.com/AeneasVerif/aeneas~~ <br>
  ~~A Rust verification tool that extracts a verification-friendly intermediate representation.~~

- ~~**F\*** – https://fstar-lang.org~~ <br>
  ~~A proof-oriented functional programming language aimed at program verification.~~

- **OCaml** – https://ocaml.org  
  A functional programming language widely used in compilers, formal methods, and verification tooling.

- **Dune** – https://dune.build  
  A fast and reliable build system for OCaml projects.

- **Python** – https://www.python.org  
  The language used to implement the benchmarking framework and orchestration scripts.

## Overview

The maintained runtime has three main parts:

- `src/main.py`: the unified entry point. By default it opens a home TUI where you can launch the benchmark TUI or the Copilot config TUI.
- `src/benchmark/`: benchmark workspaces, task loading, Verina dataset support, Copilot tools, and the benchmark TUI.
- `src/copilot/`: Copilot SDK integration, config persistence, and the config TUI.

Benchmark runs can still be executed non-interactively by passing `--task` to the main executable.

## Project Structure

```
src/
├── __main__.py       # Supports `python -m src`
├── main.py           # Unified launcher + CLI entry point
├── benchmark/        # Benchmark and workspace management, examples loaders, task runners,  
├── agent/            # SDK specific implemenations of the model interface
├── models/           # Shared model interface, and tool definitions
├── tui/              # Implementations of TUI interfaces
├── utils/            # Shared utilities, logging helpers
└── validators/       # cargo, lean, and hax validators

benchmarks/           # Generated benchmark workspaces and results
examples/             # Task JSON files and the Verina dataset
tests/                # Split by area: benchmark/, agent/, devcontainer/
```

## Installation

### Prerequisites

- Docker with the repository opened in the provided devcontainer
- Python 3.11 or higher inside the container
- Optional verifier tooling if you want the full validator pipeline available

### Setup

Use the devcontainer environment. The container already has all dependencies installed

> Do not create a local `.venv` in the repository!

1. Create a GitHub Personal Access Token:
   - GitHub -> Settings -> Developer settings -> Personal access tokens
   - Generate new token (classic) with following scope:
     - `read:packages`

2. Log in from terminal:

```bash
docker login ghcr.io
```

3. Enter:
 * **Username**: your GitHub username
 * **Password**: your GitHub token, **not** your GitHub password

## Usage

### Start the Main TUI

Open the launcher TUI:

```bash
python -m src
```

If installed as a package, the same entry point is available as:

```bash
rust-verification
```

From the launcher you can open either:

- the benchmark TUI
- the Copilot config TUI

### Open a Specific TUI Directly

```bash
python -m src --tui
python -m src --config-tui
```

### Run a Benchmark Non-Interactively

Use the unified executable with `--task`:

```bash
python -m src --model gpt-4 --task examples/simple_rust_task.json
```

### Command Line Options

```
--tui                Open the benchmark TUI directly
--config-tui         Open the Copilot config TUI directly
--list-verina        List available Verina benchmark IDs
--model MODEL        Model to use (default: gpt-4)
--task PATH          Path to a benchmark task JSON file
--output PATH        Output JSON file (default: benchmark_result.json)
--workspace PATH     Persistent workspace directory (optional)
--validators NAMES   Validators to run: cargo, lean, hax, all
--log-level LEVEL    Logging level: DEBUG, INFO, WARNING, ERROR
--log-file PATH      Optional log file path
```

### Example

```bash
# Run with specific validators
python -m src \
  --model gpt-4 \
  --task examples/simple_rust_task.json \
  --validators cargo hax \
  --output results/my_benchmark.json \
  --log-level DEBUG
```

## Task Definition Format

Tasks are defined in JSON files:

```json
{
  "id": "unique_task_id",
  "problem_statement": "Description of the problem to solve",
  "difficulty": "easy|medium|hard|expert",
  "expected_properties": [
    "Property 1 to verify",
    "Property 2 to verify"
  ],
  "language": "rust",
  "metadata": {
    "category": "optional_category",
    "tags": ["tag1", "tag2"]
  }
}
```

See `examples/simple_rust_task.json` for a complete example.

## Benchmark Flow

1. **Load Task**: Parse JSON task definition
2. **Generate Artifacts**: Use AI model to generate:
   - Rust implementation
   - Tests
   - Formal specification
   - Proof attempt
3. **Create Workspace**: Set up temporary Cargo project
4. **Run Validators**: Execute all configured validators
5. **Collect Results**: Gather metrics and validation results
6. **Output JSON**: Save structured results

## Results Format

The framework outputs a JSON file with:

```json
{
  "task_id": "task_identifier",
  "model_name": "gpt-4",
  "timestamp": "2026-02-16T10:56:53.700Z",
  "artifacts": {
    "rust_implementation": "...",
    "tests": "...",
    "specification": "...",
    "proof": "...",
    "generation_time": 1.23,
    "token_usage": {"prompt_tokens": 100, "completion_tokens": 200}
  },
  "validation_results": [
    {
      "validator_name": "cargo_test",
      "status": "passed|failed|skipped|error",
      "execution_time": 0.5,
      "stdout": "...",
      "stderr": "...",
      "error_message": null
    }
  ],
  "total_time": 5.67,
  "success": true,
  "error": null
}
```

## Notes

- `benchmarks/` contains generated workspaces, not framework source code.
- `examples/` is now limited to maintained task inputs and the Verina dataset.
- `src/models/model_interface.py` is still relevant: it is the shared contract between the benchmark runner and the Copilot-backed model implementation.

## Development

### Running Tests

```bash
pytest tests/
```

### Code Formatting

```bash
# Format code
black src/ tests/

# Lint code
ruff check src/ tests/
```

### Type Checking

```bash
mypy src/
```

## Dependency Automation

Dependabot is configured in `.github/dependabot.yml` and runs weekly for:

- Docker image dependencies in `.devcontainer/Dockerfile`
- Python dependencies from `requirements.txt` and `pyproject.toml`
- GitHub Actions workflow dependencies

Dependabot pull requests are labeled for easier review and grouped by ecosystem. For devcontainer
dependency updates, `.github/workflows/build-devcontainer.yml` runs on pull requests to rebuild and
verify the image, then publishes the devcontainer image to GHCR after changes are merged to `main`.

## Current Limitations

- The Copilot SDK integration is a placeholder (actual SDK integration needed)
- Some validators require external tools to be installed
- No UI or web interface (CLI only)
- No database for storing historical results
- Single-machine execution only

## Future Enhancements

- Integrate actual GitHub Copilot SDK
- Add support for auto-generated problems
- Implement result aggregation and comparison
- Add more validation tools
- Create web dashboard for results
- Support distributed execution
- Add retry logic and error recovery

