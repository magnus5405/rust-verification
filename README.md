# Rust Verification Benchmark Framework

A Python-based benchmarking framework for evaluating AI models on Rust code generation and formal verification tasks.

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

- **Verus** – https://verus-lang.github.io/verus/guide/  
  A verification tool for Rust that allows proving correctness properties of Rust programs.

- **hax** – https://hax.cryspen.com  
  A verification toolchain translating Rust programs to multiple proof backends.

- **Aeneas** – https://github.com/AeneasVerif/aeneas  
  A Rust verification tool that extracts a verification-friendly intermediate representation.

- **F\*** – https://fstar-lang.org  
  A proof-oriented functional programming language aimed at program verification.

- **OCaml** – https://ocaml.org  
  A functional programming language widely used in compilers, formal methods, and verification tooling.

- **Dune** – https://dune.build  
  A fast and reliable build system for OCaml projects.

- **Python** – https://www.python.org  
  The language used to implement the benchmarking framework and orchestration scripts.

## Overview

This framework uses the GitHub Copilot SDK to benchmark AI models for:
- **Code Generation**: Generating Rust implementations
- **Specification Generation**: Creating formal specifications
- **Test Generation**: Producing comprehensive tests
- **Proof Generation**: Generating formal proofs or verification artifacts

The framework validates results using multiple verification tools:
- **cargo test**: Standard Rust testing
- **Lean**: Theorem proving and formal reasoning
- **Verus**: Rust verification
- **Hax**: Rust to proof-oriented translation
- **Aeneas**: Rust semantics and translation support

## Architecture

The framework is organized into clear modules:

```
src/
├── copilot/          # GitHub Copilot SDK wrapper
│   └── client.py     # Model client implementation
├── benchmarks/       # Benchmark core
│   ├── task_types.py # Data structures
│   └── task_runner.py # Task orchestration
├── validators/       # Validation pipeline
│   ├── base.py       # Validator interface
│   ├── cargo.py      # Cargo test validator
│   ├── lean.py       # Lean theorem prover
│   ├── verus.py      # Verus verifier
│   ├── hax.py        # Hax pipeline
│   └── aeneas.py     # Aeneas integration
├── models/           # Model interfaces
│   └── model_interface.py
└── utils/            # Utilities
    ├── logging.py    # Logging setup
    └── timing.py     # Timing utilities
```

## Installation

### Prerequisites

- Python 3.11 or higher
- (Optional) Rust toolchain with cargo
- (Optional) Verification tools: lean, verus, cargo-hax

### Setup

```bash
# Clone the repository
git clone https://github.com/magnus5405/rust-verification.git
cd rust-verification

# Install Python dependencies
pip install -r requirements.txt

# Or install in development mode
pip install -e .
```

## Usage

### Running a Benchmark

Use the CLI script to run a benchmark:

```bash
python scripts/run_benchmark.py --model gpt-4 --task examples/simple_rust_task.json
```

### Command Line Options

```
--model MODEL         Model to use (default: gpt-4)
--task PATH          Path to benchmark task JSON (required)
--output PATH        Output JSON file (default: benchmark_result.json)
--workspace PATH     Persistent workspace directory (optional)
--validators NAMES   Validators to run: cargo, lean, verus, hax, aeneas, all (default: all)
--log-level LEVEL    Logging level: DEBUG, INFO, WARNING, ERROR (default: INFO)
--log-file PATH      Optional log file path
```

### Example

```bash
# Run with specific validators
python scripts/run_benchmark.py \
  --model gpt-4 \
  --task examples/simple_rust_task.json \
  --validators cargo verus \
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

## Extending the Framework

### Adding a New Validator

1. Create a new file in `src/validators/`
2. Inherit from `ValidatorBase`
3. Implement the `validate()` method
4. Add to the validators list in `run_benchmark.py`

Example:

```python
from src.validators.base import ValidatorBase, ValidationResult

class MyValidator(ValidatorBase):
    def __init__(self):
        super().__init__("my_validator")
    
    async def validate(self, workspace: Path) -> ValidationResult:
        # Your validation logic here
        pass
```

### Adding a New Model

1. Create a new file in `src/copilot/` or `src/models/`
2. Inherit from `ModelInterface`
3. Implement the required methods:
   - `generate_code()`
   - `generate_spec()`
   - `generate_tests()`
   - `generate_proof()`

## Development

### Running Tests

```bash
pytest tests/
```

### Code Formatting

```bash
# Format code
black src/ scripts/

# Lint code
ruff check src/ scripts/
```

### Type Checking

```bash
mypy src/
```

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

## License

MIT License - see LICENSE file for details

## Contributing

Contributions are welcome! Please feel free to submit issues or pull requests.


