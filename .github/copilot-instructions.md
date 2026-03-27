# Copilot Instructions for rust-verification

## Repository Overview

This repository is a Python toolkit for running Rust verification benchmarks with GitHub Copilot. The maintained user entry point is a single launcher that opens a TUI for either benchmark execution or Copilot configuration.

### Project Type
- **Language**: Python (generates and validates Rust code)
- **Primary Focus**: Copilot-driven Rust benchmark orchestration and verification workflows
- **Verification pipeline**: In-session stages (build, tests, hax, Lean, metrics) inside benchmark runs
- **Architecture**: Textual TUIs plus async Copilot benchmark sessions and optional reporting CLI

## Project Structure

### Current Implementation

The current structure is:

```
rust-verification/
├── .devcontainer/        # Canonical dev environment definition
├── .github/              # GitHub configuration and Copilot instructions
├── benchmarks/           # Generated benchmark workspaces and results
├── examples/             # Predefined tasks (examples/tasks), Verina dataset, samples
├── src/
│   ├── __main__.py       # `python -m src`
│   ├── main.py           # Unified launcher, direct TUI selection, CLI benchmark mode
│   ├── benchmark/        # Sessions, workspace, loaders, reporting, Verina, benchmark TUI
│   ├── agent/            # Copilot client adapter
│   ├── copilot/          # Config TUI, config persistence
│   ├── models/           # Shared model interface contract
│   ├── utils/            # Shared logging helpers
│   └── tui/              # Benchmark, report, and config TUIs
├── tests/
│   ├── benchmark/        # Benchmark and tool tests
│   ├── copilot/          # Copilot client and TUI tests
│   └── devcontainer/     # Devcontainer verification checks
├── pyproject.toml        # Package metadata and console scripts
├── requirements.txt      # Runtime and dev Python dependencies
└── README.md             # User-facing project documentation
```

Important structure notes:

- `src/benchmark/` is the canonical package. Do not reintroduce `src/benchmarks/`.
- `benchmarks/` is generated runtime data, not framework source.
- `src/models/model_interface.py` is still part of the shared model contract; align new code with it.
- Example scaffolding files that are not part of the maintained runtime have been removed.

## Development Guidelines

### Language Preferences
- **Python**: This is a Python project - follow PEP 8 and project conventions
  - Use type hints for all function signatures
  - Add docstrings for all public functions and classes
  - Use dataclasses for structured data (see `src/benchmark/types.py`, `src/benchmark/loader/predefined.py`)
  - Use async/await for concurrent operations in benchmark sessions and I/O
  - Line length: 100 characters (configured in pyproject.toml)
  - Format with `black`, lint with `ruff`, type-check with `mypy`

- **Generated Rust Code**: When AI generates Rust for benchmarking
  - Follow standard Rust conventions
  - Prefer safe Rust over unsafe
  - Include documentation comments
  - Generate appropriate Cargo.toml configurations

### Code Quality Standards
- **Safety First**: Prioritize correctness and safety over performance
- **Documentation**: All public APIs must be documented with docstrings
- **Testing**: All code should have corresponding pytest tests
- **Modularity**: Follow patterns in `benchmark_session.py`, workspace, and loaders
- **Error Handling**: Pipeline stages should record failures in metrics without crashing the runner when possible

### Dev Environment

- This repository is meant to be developed inside the checked-in `.devcontainer`.
- The container config points VS Code to `/opt/venv/bin/python3`.
- Never create a project-local `.venv` for this repository.
- When updating docs, scripts, or instructions, assume the devcontainer is the supported environment.

## Build and Test Instructions

### Setup

**Prerequisites**:
- Python 3.11 or higher in the devcontainer
- Devcontainer provides Rust, Lean, hax, and related tooling for full pipeline runs

**Installation**:
```bash
# Use the devcontainer interpreter/environment.
# Do not create a local .venv.

# Install Python dependencies
pip install -r requirements.txt

# Or install in development mode with dev dependencies
pip install -e ".[dev]"
```

### Testing

```bash
# Run all tests
pytest

# Run tests with verbose output
pytest -v

# Run benchmark-focused tests
pytest tests/benchmark/

# Run Copilot/TUI tests
pytest tests/copilot/

# Run devcontainer validation checks
pytest tests/devcontainer/
```

### Code Quality

**Format**:
```bash
# Format all Python code (line length: 100)
black src/ tests/
```

**Lint**:
```bash
# Lint with ruff
ruff check src/ tests/

# Auto-fix issues
ruff check --fix src/ tests/
```

**Type Check**:
```bash
# Type check with mypy
mypy src/
```

### Running Benchmarks

```bash
# Open the main launcher TUI
python -m src

# Open the benchmark TUI directly
python -m src --benchmark-tui

# Open the reporting TUI directly
python -m src --report-tui

# Open the Copilot config TUI directly
python -m src --config-tui

# List predefined tasks and run one (requires GITHUB_TOKEN)
python -m src benchmark list-tasks
python -m src benchmark run --task <task_id> --model gpt-4 --repeat 1

# Generate comparison plots from saved runs
python -m src benchmark report --input benchmarks --output reports/model-comparison
```

## Important Notes for Copilot Coding Agent

### When Adding New Features
1. **Follow existing patterns**: Look at `src/benchmark/` (especially `benchmark_session.py`, `workspace.py`, reporting) and `src/copilot/`
2. **Use dataclasses**: Follow patterns in `src/benchmark/types.py` and loader modules
3. **Async by default**: Benchmark sessions and Copilot I/O use async/await
4. **Inherit from base classes**: Model implementations align with `ModelInterface` where used
5. **Update tests**: Add pytest tests under the relevant split test folder
6. **Update documentation**: Update README.md if adding user-facing features

### Common Workflows

**Adding a New Model**:
1. Create file in `src/models/` or `src/copilot/`
2. Inherit from `ModelInterface`
3. Implement: `generate_code()`, `generate_spec()`, `generate_tests()`, `generate_proof()`
4. Keep the interface minimal and aligned with existing benchmark session usage

**Creating predefined tasks**:
- Add a directory under `examples/tasks/<category>/<slug>/` with `task.yaml` and inputs (`input.rs`, `input.txt`, or a `crate/` tree)
- See `src/benchmark/loader/predefined.py` for parsed fields and `benchmark list-tasks` for discovery

### Code Patterns to Follow

**Data Models**:
- Use `@dataclass` decorator
- Include type hints for all fields
- Use `field(default_factory=dict)` for mutable defaults
- Implement `__post_init__` for validation

**Testing**:
- Use pytest with pytest-asyncio
- Organize tests in test classes
- Use descriptive test names
- Test both success and error paths

### Dependencies
When adding dependencies:
- **Python**: Add to `requirements.txt` with version constraints
- **Dev dependencies**: Add to `pyproject.toml` under `[project.optional-dependencies]`
- **Prefer standard library** when possible
- **Check for security vulnerabilities** before adding

### Key Files to Understand
- `src/main.py`: Unified entry point, launcher, and `benchmark` CLI
- `src/benchmark/benchmark_session.py`: Shared Copilot benchmark session orchestration
- `src/benchmark/types.py`: Core benchmark datatypes
- `src/benchmark/loader/predefined.py`: Predefined task discovery and materialization
- `src/benchmark/benchmark.py`: Benchmark TUI wiring
- `src/benchmark/reporting/`: Report generation and plots
- `src/copilot/config.py`: Copilot configuration TUI
- `tests/copilot/test_copilot.py`: Current Copilot/client/TUI test patterns

## Best Practices

1. **Trust these instructions**: The information here is curated for this specific repository. Only search for additional information if you find these instructions incomplete or incorrect.

2. **Minimal changes**: Make the smallest possible changes to achieve the goal.

3. **Test thoroughly**: Run pytest before and after changes to ensure no regressions.

4. **Follow existing patterns**: The codebase has established patterns - use them consistently:
   - Models inherit from `ModelInterface` where applicable
   - Use dataclasses for data structures
   - Use async/await for I/O operations
   - Use `src/main.py` as the only maintained top-level entry point

5. **Handle errors gracefully**: Record pipeline failures in metrics; avoid crashing the whole CLI on a single bad run where practical.

6. **Type hints everywhere**: All functions should have complete type annotations.

## Current Limitations & Future Work

**Current Limitations**:
- Full verification pipeline expects devcontainer tooling (Rust, Lean, hax, etc.)
- No persistent storage for results beyond workspace files and JSON outputs
- The launcher is TUI-only, not a web UI
- Single-machine execution only
