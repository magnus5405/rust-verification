# Copilot Instructions for rust-verification

## Repository Overview

This repository is a **Python-based benchmarking framework for evaluating AI models on Rust code generation and formal verification tasks**. The framework uses AI models to generate Rust code, specifications, tests, and proofs, then validates the results using multiple verification tools.

### Project Type
- **Language**: Python (generates and validates Rust code)
- **Primary Focus**: Benchmarking AI models for Rust code generation
- **Validation Tools**: cargo test, Lean, Verus, Hax, Aeneas
- **Architecture**: Async Python framework with modular validator plugins

## Project Structure

### Current Implementation
The repository is a fully-implemented Python framework with the following structure:

```
rust-verification/
├── .github/              # GitHub configuration and copilot instructions
├── src/                  # Python source code
│   ├── benchmarks/       # Core benchmark task runner and data types
│   ├── copilot/          # GitHub Copilot SDK client wrapper
│   ├── models/           # Model interface definitions
│   ├── utils/            # Logging and timing utilities
│   └── validators/       # Validation pipeline (cargo, lean, verus, hax, aeneas)
├── tests/                # pytest test suite
├── scripts/              # CLI scripts (run_benchmark.py)
├── examples/             # Example task definitions and custom implementations
├── docs/                 # Documentation
├── pyproject.toml        # Python package configuration
├── requirements.txt      # Python dependencies
└── README.md            # Project documentation
```

## Development Guidelines

### Language Preferences
- **Python**: This is a Python project - follow PEP 8 and project conventions
  - Use type hints for all function signatures
  - Add docstrings for all public functions and classes
  - Use dataclasses for structured data (see `task_types.py`)
  - Use async/await for concurrent operations (see validators)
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

## Build and Test Instructions

### Setup

**Prerequisites**:
- Python 3.11 or higher
- (Optional) Rust toolchain for cargo validator
- (Optional) Verification tools: lean, verus, cargo-hax, aeneas

**Installation**:
```bash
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

# Run specific test file
pytest tests/test_framework.py

# Run with async test support (already configured)
pytest tests/
```

### Code Quality

**Format**:
```bash
# Format all Python code (line length: 100)
black src/ scripts/ tests/
```

**Lint**:
```bash
# Lint with ruff
ruff check src/ scripts/ tests/

# Auto-fix issues
ruff check --fix src/ scripts/ tests/
```

**Type Check**:
```bash
# Type check with mypy
mypy src/
```

### Running Benchmarks

```bash
# Basic benchmark run
python scripts/run_benchmark.py --model gpt-4 --task examples/simple_rust_task.json

# With specific validators
python scripts/run_benchmark.py \
  --model gpt-4 \
  --task examples/binary_search_task.json \
  --validators cargo verus \
  --output results/my_benchmark.json

# With debug logging
python scripts/run_benchmark.py \
  --model gpt-4 \
  --task examples/simple_rust_task.json \
  --log-level DEBUG \
  --log-file benchmark.log
```

## Important Notes for Copilot Coding Agent

### When Adding New Features
1. **Follow existing patterns**: Look at existing validators or models before implementing new ones
2. **Use dataclasses**: Follow the pattern in `task_types.py` for structured data
3. **Async by default**: All validators use async/await pattern
4. **Inherit from base classes**: New validators inherit from `ValidatorBase`, models from `ModelInterface`
5. **Update tests**: Add pytest tests following the pattern in `tests/test_framework.py`
6. **Update documentation**: Update README.md if adding user-facing features

### Common Workflows

**Adding a New Validator**:
1. Create `src/validators/my_validator.py`
2. Inherit from `ValidatorBase`
3. Implement `async def validate(self, workspace: Path) -> ValidationResult`
4. Handle tool unavailability gracefully (return SKIPPED status)
5. Add to validator list in `scripts/run_benchmark.py`
6. Add tests in `tests/test_framework.py`

**Adding a New Model**:
1. Create file in `src/models/` or `src/copilot/`
2. Inherit from `ModelInterface`
3. Implement: `generate_code()`, `generate_spec()`, `generate_tests()`, `generate_proof()`
4. See `examples/custom_model.py` for reference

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
- `src/benchmarks/task_runner.py`: Main orchestration logic
- `src/benchmarks/task_types.py`: All data structures
- `src/validators/base.py`: Validator interface
- `scripts/run_benchmark.py`: CLI entry point
- `examples/`: Reference implementations

## Best Practices

1. **Trust these instructions**: The information here is curated for this specific repository. Only search for additional information if you find these instructions incomplete or incorrect.

2. **Minimal changes**: Make the smallest possible changes to achieve the goal.

3. **Test thoroughly**: Run pytest before and after changes to ensure no regressions.

4. **Follow existing patterns**: The codebase has established patterns - use them consistently:
   - Validators inherit from `ValidatorBase`
   - Models inherit from `ModelInterface`
   - Use dataclasses for data structures
   - Use async/await for I/O operations

5. **Handle errors gracefully**: Validators should skip if tools are unavailable, not crash.

6. **Type hints everywhere**: All functions should have complete type annotations.

## Current Limitations & Future Work

**Current Limitations**:
- Copilot SDK integration is a placeholder (needs actual SDK)
- Validators require external tools to be installed
- No persistent storage for results (JSON output only)
- No web UI (CLI only)
- Single-machine execution only

**Future Enhancements** (not yet implemented):
- Actual GitHub Copilot SDK integration
- Result database and aggregation
- Web dashboard for visualizing results
- Distributed execution support
- Auto-generated problem sets
- More validation tools and verifiers

When working on future enhancements, update these instructions to reflect what's been implemented.
