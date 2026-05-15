# Copilot Instructions for rust-verification

## Repository Overview

This repository is a Python toolkit for running Rust verification benchmarks through a shared, SDK-agnostic model layer.
The maintained user entry point is `src/main.py`, which launches Textual TUIs for benchmark execution, reporting, and SDK configuration, and also exposes the benchmark/report CLI.

### Project Type
- **Language**: Python
- **Primary Focus**: Rust verification benchmark orchestration, tool execution, metrics, and reporting
- **Model Architecture**: SDK-agnostic interfaces in `src/models/model_interface.py`, concrete SDK implementations in `src/models/sdk/`, and adapters in `src/models/adapters.py`
- **UI Surface**: Textual TUIs in `src/tui/`
- **Execution Model**: Async sessions, shared benchmark pipeline state, and workspace-scoped tools

## Non-Negotiable Architecture Rules

### Always use the SDK-agnostic interface

All product code outside the SDK integration layer must go through the shared interfaces and orchestration helpers.

Use these abstractions:
- `src/models/model_interface.py`
  - `SDKClient`
  - `SDKSession`
  - `SessionConfiguration`
  - `SDKSessionEvent` / `SDKSessionEventType`
  - `ConfigModelInterface`
  - `ConfigChatSessionInterface`
- `src/models/model_manager.py`
  - `ModelManager`
- `src/models/adapters.py`
  - adapter layer between vendor SDKs and the shared interfaces

Do **not** do this in CLI code, benchmark code, TUI code, config flows, or tests for those layers:
- Import `copilot` SDK types directly
- Construct `CopilotClient`, `CopilotSession`, or other vendor SDK objects directly
- Reach into `CopilotClientImpl` or another concrete SDK implementation from `src/main.py`, `src/benchmark/`, or `src/tui/`
- Add new app logic that depends on vendor-specific event enums, permission handlers, or session methods

Allowed vendor-specific code belongs only in:
- `src/models/sdk/*.py`
- `src/models/adapters.py`

If a feature cannot be expressed through the shared interfaces yet, extend the shared interfaces first, then adapt the SDK implementation behind them.

### Never bypass shared settings/config resolution

Runtime credentials and model settings must be resolved through the shared settings layer:
- `src/tui/settings.py`
- `src/models/config/config.py`

Do **not** introduce new direct environment-variable reads in UI or benchmark orchestration when the shared settings layer already owns that configuration.

Important current behavior:
- The active SDK is selected via shared settings
- Copilot tokens can come from the Configuration TUI settings or from `.env` / environment fallback
- Benchmark CLI and TUI must honor the same shared settings resolution path

### New SDK integrations must plug into the same abstraction

When adding a new SDK:
1. Implement the SDK-specific logic in `src/models/sdk/<sdk>.py`
2. Adapt it to `SDKClient` / `SDKSession` in `src/models/adapters.py`
3. Register it in `ClientLoader`
4. Expose it to configuration via the config provider registry
5. Consume it only through `ModelManager`, `SessionConfiguration`, and the config interfaces

Do **not** create a second parallel integration path for a new SDK.

## Current Project Structure

```
rust-verification/
├── .devcontainer/                 # Canonical dev environment
├── .github/                       # GitHub config, skills, and these instructions
├── benchmarks/                    # Generated benchmark workspaces and results
├── examples/                      # Predefined benchmark tasks and sample inputs
├── reports/                       # Generated comparison reports
├── src/
│   ├── __main__.py                # `python -m src`
│   ├── main.py                    # Unified launcher and benchmark/report CLI
│   ├── benchmark/                 # Benchmark sessions, workspace, metrics, reporting
│   ├── models/                    # Shared model interfaces, adapters, SDK implementations, tools
│   ├── tui/                       # Benchmark, report, and config TUIs
│   └── utils/                     # Shared logging and helpers
├── tests/                         # Benchmark, model, TUI, tool, and config tests
├── pyproject.toml
├── requirements.txt
└── README.md
```

Important structure notes:
- `src/benchmark/` is the canonical benchmark package
- `benchmarks/` contains generated runtime output, not framework source
- `src/models/model_interface.py` is the shared contract for orchestration code
- `src/models/sdk/` contains SDK-specific implementations only
- `src/models/adapters.py` is the boundary where vendor SDK behavior is translated into repository interfaces
- `src/tui/settings.py` is the canonical settings persistence and resolution layer

## Key Files to Understand

- `src/main.py`
  - Unified launcher, benchmark CLI, report CLI
  - Must use `ModelManager` and shared config resolution, not concrete SDK implementations
- `src/models/model_interface.py`
  - Canonical SDK-agnostic contracts
- `src/models/model_manager.py`
  - Shared client/session orchestration surface for CLI and TUI callers
- `src/models/adapters.py`
  - Vendor SDK to repository interface adapter layer
- `src/models/sdk/copilot.py`
  - Copilot-specific implementation details
- `src/tui/settings.py`
  - Shared persisted settings and env fallback resolution
- `src/models/config/config.py`
  - Backward-compatible config helpers built on the shared settings layer
- `src/benchmark/benchmark_session.py`
  - Shared benchmark session orchestration for CLI and TUI
- `src/tui/config/services/auth.py`
  - Config-time provider layer built on the SDK-agnostic interfaces
- `src/tui/config/services/sdk_registry.py`
  - Registry of available SDK-backed config providers

## Development Guidelines

### Python conventions
- Follow PEP 8 and project conventions
- Use type hints for all function signatures
- Add docstrings for public functions and classes
- Use async/await for I/O and session orchestration
- Prefer small, composable helpers over deeply coupled logic
- Line length: 100 characters
- Format with `black`, lint with `ruff`, type-check with `mypy`

### Code quality
- Prioritize correctness and safety over cleverness
- Keep benchmark orchestration resilient: record failures in metrics when possible
- Maintain test coverage for behavioral changes
- Preserve separation between:
  - SDK-agnostic orchestration
  - SDK-specific implementation
  - UI state and rendering
  - workspace-bound tools
- After making changes, run `ruff` and `mypy` on both `src` and `tests`

### Settings and auth
- Reuse `resolve_runtime_settings()` and related helpers
- Keep credential handling centralized
- Do not duplicate token resolution logic in multiple surfaces

## Build and Test Instructions

### Environment

- Develop inside the checked-in `.devcontainer`
- The container config points VS Code to `/opt/venv/bin/python3`
- Do not create a project-local `.venv`

### Install

```bash
pip install -r requirements.txt
```

Or for development:

```bash
pip install -e ".[dev]"
```

### Tests

```bash
# Full test suite
pytest tests/

# Benchmark-focused tests
pytest tests/benchmark/

# Model and adapter tests
pytest tests/models/

# TUI tests
pytest tests/tui/
```

### Code quality

```bash
# Format
black src/ tests/

# Lint
ruff check src/ tests/
ruff check src/ tests/ --fix

# Type check
mypy src/
```

## Running the App

```bash
# Main launcher
python -m src

# Direct TUI entry points
python -m src --benchmark-tui
python -m src --report-tui
python -m src --config-tui

# Benchmark CLI
python -m src benchmark list-tasks
python -m src benchmark run --task <task_id> --model <model_name> --repeat 1

# Report CLI
python -m src benchmark report --input benchmarks --output reports/model-comparison
```

Authentication/config notes:
- The active SDK is resolved from shared settings
- Copilot token resolution can come from the Configuration TUI or `.env` / environment fallback
- Benchmark CLI and TUI should behave consistently because both go through the shared settings/model layers

## Common Workflows

### Adding or changing benchmark behavior
1. Start with `src/benchmark/benchmark_session.py`, `src/models/tools.py`, and the relevant TUI service/controller files
2. Keep orchestration SDK-agnostic
3. Update benchmark tests under `tests/benchmark/` and `tests/tui/` as needed
4. Update `README.md` for user-visible behavior changes

### Adding a new SDK
1. Add `src/models/sdk/<sdk>.py`
2. Adapt it in `src/models/adapters.py`
3. Register it via `ClientLoader`
4. Wire it into config/provider registry
5. Ensure benchmark CLI, benchmark TUI, and config TUI continue to talk only to shared interfaces
6. Add tests for the adapter and provider behavior

### Extending the shared model contract
1. Change `src/models/model_interface.py`
2. Update adapters and concrete SDK implementations
3. Update orchestration callers only to the extent needed by the shared interface
4. Add or update tests for interface behavior

## Patterns to Follow

### Data models
- Use `@dataclass` where structured state is appropriate
- Use `field(default_factory=...)` for mutable defaults
- Keep state containers small and explicit

### Testing
- Use pytest and pytest-asyncio
- Cover success and failure paths
- Add regression tests when fixing interface-boundary bugs
- When changing shared abstractions, update adapter tests first

### Error handling
- Prefer surfacing actionable errors through shared abstractions
- Avoid silent fallbacks that hide SDK/configuration mistakes
- Keep logs and metrics useful for diagnosing failed benchmark runs

## Best Practices

1. Make the smallest change that preserves the architecture boundary.
2. Prefer extending the shared abstraction over duplicating SDK-specific logic in callers.
3. Keep SDK imports out of CLI/TUI/benchmark orchestration code.
4. Keep config/token/model resolution centralized in the shared settings layer.
5. Run `ruff`, `mypy`, and relevant `pytest` targets for touched areas.
6. Update docs when architecture or user-visible behavior changes.

## Red Flags

Stop and reconsider if a change does any of the following:
- Imports `copilot` directly outside `src/models/sdk/` or `src/models/adapters.py`
- Imports or unwraps `CopilotClientImpl` from `src/main.py`, `src/benchmark/`, or `src/tui/`
- Reads `GITHUB_TOKEN` directly in orchestration code instead of using shared settings/config helpers
- Introduces a second code path for one SDK that bypasses `ModelManager`
- Adds SDK-specific event handling in app code instead of adapting it in the model layer

The repository is intentionally moving toward multi-SDK support. Preserve that direction in every change.
