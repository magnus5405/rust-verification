# Copilot Instructions for rust-verification

## Repository Overview

This repository is designed for **benchmarking AI models for Rust code generation and formal verification**. The project evaluates how well AI models can generate correct, safe, and verifiable Rust code.

### Project Type
- **Language**: Hybrid Python/Rust project
- **Primary Focus**: Benchmarking and testing AI-generated Rust code
- **Target**: Formal verification and code quality assessment

## Project Structure

### Current State
The repository is in its initial setup phase. The expected structure will include:

- **Rust components**: Source code to be generated and verified (will be in standard Rust project structure with `Cargo.toml`)
- **Python components**: Benchmarking framework and test harness
- **Test suite**: Formal verification tests and code quality checks
- **Documentation**: API docs, verification guidelines, and benchmark results

### Expected Directory Layout
```
rust-verification/
├── .github/              # GitHub configuration and workflows
├── src/                  # Rust source code (to be added)
├── tests/                # Test suites (to be added)
├── benchmarks/           # Benchmarking scripts (to be added)
├── docs/                 # Documentation (to be added)
├── Cargo.toml           # Rust package manifest (to be added)
└── README.md            # Project documentation
```

## Development Guidelines

### Language Preferences
- **Rust**: Follow standard Rust conventions from The Rust Book
  - Use `cargo fmt` for formatting
  - Use `cargo clippy` for linting
  - Prefer safe Rust over unsafe
  - Add comprehensive documentation comments (`///`)
  - Use descriptive error types

- **Python**: Follow PEP 8 style guidelines
  - Use type hints for function signatures
  - Add docstrings for functions and classes
  - Use meaningful variable names

### Code Quality Standards
- **Safety First**: Given the verification focus, prioritize memory safety and correctness
- **Documentation**: All public APIs must be documented
- **Testing**: All code should have corresponding tests
- **Verification**: Where possible, include formal verification proofs or annotations

## Build and Test Instructions

### Rust Components
When Rust code is added to this repository:

**Setup**:
```bash
# Ensure Rust toolchain is installed
rustc --version  # Should be Rust 1.70 or later

# Install dependencies
cargo build
```

**Build**:
```bash
cargo build --release
```

**Test**:
```bash
cargo test
cargo test --release  # For performance-critical tests
```

**Lint**:
```bash
cargo clippy -- -D warnings
cargo fmt --check
```

### Python Components
When Python code is added to this repository:

**Setup**:
```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies (when requirements.txt exists)
pip install -r requirements.txt
```

**Test**:
```bash
pytest  # When tests are added
```

**Lint**:
```bash
pylint src/  # When source code exists
black --check .
mypy .
```

## Important Notes for Copilot Coding Agent

### When Adding New Features
1. **Always start with tests**: Write tests first when possible (TDD approach)
2. **Run existing tests**: Before and after changes to ensure no regressions
3. **Check for existing patterns**: Search for similar code in the repository before implementing
4. **Documentation**: Update relevant documentation when adding new features

### Common Commands
Since this is a new repository, here are the typical commands that will be used once the project structure is in place:

- `cargo new <name>` - Create new Rust project
- `cargo add <dependency>` - Add Rust dependencies
- `cargo test` - Run Rust tests
- `cargo clippy` - Lint Rust code
- `cargo doc --open` - Generate and view documentation

### Verification Focus
This repository is specifically for benchmarking AI code generation and verification:
- **Prioritize correctness over performance**
- **Add assertions and invariants** where applicable
- **Consider formal verification tools** like Creusot, Prusti, or Kani when implementing critical code
- **Document safety properties** in comments

### Dependencies
When adding dependencies:
- **Rust**: Add to `Cargo.toml` and justify the dependency
- **Python**: Add to `requirements.txt` with version pins
- **Prefer well-maintained, widely-used libraries**
- **Check for security vulnerabilities** before adding

### CI/CD Expectations
When GitHub Actions workflows are added, they will likely include:
- Rust compilation checks
- Test execution
- Clippy linting
- Format checking
- Security scanning
- Documentation generation

Always ensure your changes pass all CI checks before finalizing.

## Best Practices

1. **Trust these instructions**: The information here is curated for this specific repository. Only search for additional information if you find these instructions incomplete or incorrect.

2. **Minimal changes**: Make the smallest possible changes to achieve the goal.

3. **Test thoroughly**: Since this is a verification-focused project, testing is critical.

4. **Document verification properties**: When implementing code, document what properties it should maintain and how they can be verified.

5. **Follow Rust idioms**: Use iterators, pattern matching, and type system features appropriately.

## Future Development

As this repository grows, expect:
- Benchmark suites comparing different AI models
- Formal verification examples and test cases
- Integration with verification tools
- Comprehensive test coverage metrics
- Performance benchmarking infrastructure

When these components are added, update these instructions accordingly.
