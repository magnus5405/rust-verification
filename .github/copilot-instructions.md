# Copilot Instructions for rust-verification

## Repository Overview

This repository is a Python toolkit for running Rust verification benchmarks with GitHub Copilot. The maintained user entry point is a single launcher that opens a TUI for either benchmark execution or Copilot configuration.

### Project Type
- **Language**: Python (generates and validates Rust code)
- **Primary Focus**: Copilot-driven Rust benchmark orchestration and verification workflows
- **Validation Tools**: cargo test, Lean, Hax
- **Architecture**: Textual TUIs plus async benchmark/validator pipeline

## Project Structure

### Current Implementation

The current structure is:

```
rust-verification/
├── .devcontainer/        # Canonical dev environment definition
├── .github/              # GitHub configuration and Copilot instructions
├── benchmarks/           # Generated benchmark workspaces and results
├── examples/             # Maintained task JSON files and Verina dataset
├── src/
│   ├── __main__.py       # `python -m src`
│   ├── main.py           # Unified launcher, direct TUI selection, CLI benchmark mode
│   ├── benchmark/        # Benchmark TUI, workspace management, task runner, Verina loader, tools
│   ├── copilot/          # Copilot SDK client, config TUI, config persistence, logging helpers
│   ├── models/           # Shared model interface contract
│   ├── utils/            # Shared logging helpers
│   └── validators/       # Validation pipeline (cargo, lean, hax)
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
- `src/models/model_interface.py` is still used by `TaskRunner` and `CopilotClient`; it is not dead code.
- Example scaffolding files that are not part of the maintained runtime have been removed.

## Development Guidelines

### Language Preferences
- **Python**: This is a Python project - follow PEP 8 and project conventions
  - Use type hints for all function signatures
  - Add docstrings for all public functions and classes
  - Use dataclasses for structured data (see `src/benchmark/task_types.py`)
  - Use async/await for concurrent operations in the benchmark and validator pipeline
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
- **Modularity**: Use the validator pattern - inherit from `ValidatorBase`
- **Error Handling**: Validators should gracefully skip if tools are unavailable

### Dev Environment

- This repository is meant to be developed inside the checked-in `.devcontainer`.
- The container config points VS Code to `/opt/venv/bin/python3`.
- Never create a project-local `.venv` for this repository.
- When updating docs, scripts, or instructions, assume the devcontainer is the supported environment.

## Build and Test Instructions

### Setup

**Prerequisites**:
- Python 3.11 or higher in the devcontainer
- (Optional) Rust toolchain for cargo validator
- (Optional) Verification tools: lean, cargo-hax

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
python -m src --tui

# Open the Copilot config TUI directly
python -m src --config-tui

# Run a benchmark non-interactively
python -m src \
  --model gpt-4 \
  --task examples/binary_search_task.json \
  --validators cargo hax \
  --output results/my_benchmark.json
```

## Important Notes for Copilot Coding Agent

### When Adding New Features
1. **Follow existing patterns**: Look at `src/benchmark/`, `src/copilot/`, and the validators before implementing new pieces
2. **Use dataclasses**: Follow the pattern in `src/benchmark/task_types.py` for structured data
3. **Async by default**: Validators and benchmark execution use async/await
4. **Inherit from base classes**: New validators inherit from `ValidatorBase`, model implementations from `ModelInterface`
5. **Update tests**: Add pytest tests under the relevant split test folder
6. **Update documentation**: Update README.md if adding user-facing features

### Common Workflows

**Adding a New Validator**:
1. Create `src/validators/my_validator.py`
2. Inherit from `ValidatorBase`
3. Implement `async def validate(self, workspace: Path) -> ValidationResult`
4. Handle tool unavailability gracefully (return SKIPPED status)
5. Add to the validator list in `src/main.py`
6. Add tests in `tests/benchmark/` or another relevant test area

**Adding a New Model**:
1. Create file in `src/models/` or `src/copilot/`
2. Inherit from `ModelInterface`
3. Implement: `generate_code()`, `generate_spec()`, `generate_tests()`, `generate_proof()`
4. Keep the interface minimal and aligned with `TaskRunner`

**Creating Task Definitions**:
- Follow JSON format in `examples/simple_rust_task.json`
- Required fields: id, problem_statement, difficulty, expected_properties
- Difficulty must be: easy, medium, hard, or expert (validated in `BenchmarkTask.__post_init__`)

### Code Patterns to Follow

**Validators**:
- Use `self._create_result()` helper to create ValidationResult
- Return SKIPPED if external tool is not available
- Use async subprocess execution
- Log important events with structured logging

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
- `src/main.py`: Unified entry point and launcher
- `src/benchmark/task_runner.py`: Main orchestration logic
- `src/benchmark/task_types.py`: All data structures
- `src/benchmark/benchmark.py`: Benchmark TUI
- `src/copilot/config.py`: Copilot configuration TUI
- `src/validators/base.py`: Validator interface
- `tests/copilot/test_copilot.py`: Current Copilot/client/TUI test patterns

## Best Practices

1. **Trust these instructions**: The information here is curated for this specific repository. Only search for additional information if you find these instructions incomplete or incorrect.

2. **Minimal changes**: Make the smallest possible changes to achieve the goal.

3. **Test thoroughly**: Run pytest before and after changes to ensure no regressions.

4. **Follow existing patterns**: The codebase has established patterns - use them consistently:
   - Validators inherit from `ValidatorBase`
   - Models inherit from `ModelInterface`
   - Use dataclasses for data structures
   - Use async/await for I/O operations
  - Use `src/main.py` as the only maintained top-level entry point

5. **Handle errors gracefully**: Validators should skip if tools are unavailable, not crash.

6. **Type hints everywhere**: All functions should have complete type annotations.

## Current Limitations & Future Work

**Current Limitations**:
- Validators require external tools to be installed
- No persistent storage for results beyond workspace files and JSON outputs
- The launcher is TUI-only, not a web UI
- Single-machine execution only

**Future Enhancements** (not yet implemented):
- Actual GitHub Copilot SDK integration
- Result database and aggregation
- Web dashboard for visualizing results
- Distributed execution support
- Auto-generated problem sets
- More validation tools and verifiers

When working on future enhancements, update these instructions to reflect what's been implemented.
