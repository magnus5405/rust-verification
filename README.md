# Rust Verification Benchmark Framework

A Python toolkit for running Rust verification benchmarks through GitHub Copilot, with Textual TUIs for benchmark execution, model comparison reports, and Copilot configuration.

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

- **hax** – https://hax.cryspen.com
  A verification toolchain translating Rust programs to multiple proof backends.

- **Aeneas** – https://github.com/AeneasVerif/aeneas
  A verification toolchain for Rust programs using Charon's intermediate representation

- **Charon** - https://https://github.com/AeneasVerif/charon
  A tool that compiles rust programs to a format usable by program verifiers such as Aeneas

- **OCaml** – https://ocaml.org
  A functional programming language widely used in compilers, formal methods, and verification tooling.

- **Dune** – https://dune.build
  A fast and reliable build system for OCaml projects.

- **Python** – https://www.python.org
  The language used to implement the benchmarking framework and orchestration scripts.

## Overview

The maintained runtime has these main parts:

- `src/main.py`: unified entry point. With no subcommand, it opens a home TUI where you can launch the benchmark TUI, the reporting TUI, or the Copilot config TUI.
- `src/benchmark/`: predefined tasks, workspaces, controller-owned benchmark orchestration, per-run metrics, batch aggregation, and the benchmark TUI.
- `src/benchmark/reporting/`: discovery of saved runs, comparison plots, and `benchmark report` / reporting TUI output.
- `src/copilot/`: Copilot SDK integration, config persistence, and the config TUI.

Verification stages (build, tests, hax, Lean, and related scoring) run through `BenchmarkController`, the single entry point used by both CLI and TUI. Session state is reflected in each run’s `results/metrics.json` and `results/pipeline_stages.json`, not via a separate validator CLI.

## Project Structure

```
src/
├── __main__.py       # Supports `python -m src`
├── main.py           # Launcher, global flags, and `benchmark` subcommands
├── benchmark/        # Sessions, workspace, loaders, aggregate metrics, reporting
├── agent/            # SDK-specific model client implementations
├── models/           # Shared model interface and tool definitions
├── tui/              # Benchmark, report, and config TUIs
└── utils/            # Shared utilities and logging helpers

benchmarks/           # Generated benchmark workspaces and results (e.g. per task/model/run)
examples/             # Predefined tasks under examples/tasks/, with sample inputs
reports/              # Default output root for `benchmark report` (created as needed)
tests/                # Split by area: benchmark/, agent/, devcontainer/
```

## Installation

### Prerequisites

- Docker with the repository opened in the provided devcontainer
- Python 3.11 or higher inside the container
- A GitHub Copilot token available either in the Configuration TUI settings or via `GITHUB_TOKEN` / `.env`

### Setup

Use the devcontainer environment. The container already has all dependencies installed.

> Do not create a local `.venv` in the repository!

To refresh the devcontainer Python environment from the local dependency file change, run:

```bash
sudo /opt/venv/bin/pip install -r requirements.txt
```

1. Create a GitHub Personal Access Token:
   - GitHub → Settings → Developer settings → Personal access tokens
   - Generate new token (classic) with scope: `read:packages`

2. Log in from terminal:

```bash
docker login ghcr.io
```

3. Enter:

- **Username**: your GitHub username
- **Password**: your GitHub token, **not** your GitHub password

For Copilot-backed benchmarks, either save the token in the Configuration TUI or set `GITHUB_TOKEN` (see your team’s docs for required Copilot/scopes).

## Usage

### Start the main launcher TUI

```bash
python -m src
```

If the package is installed, the same entry point is available as:

```bash
rust-verification
```

From the launcher you can open the benchmark TUI, the reports TUI, or the Copilot config TUI.

### Open a specific TUI directly

```bash
python -m src --benchmark-tui
python -m src --report-tui
python -m src --config-tui
```

Global options (before any subcommand):

| Option | Description |
|--------|-------------|
| `--benchmark-tui` | Open the benchmark TUI directly |
| `--report-tui` | Open the reporting / comparison TUI directly |
| `--config-tui` | Open the Copilot configuration TUI directly |
| `--log-level LEVEL` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` (default: `INFO`) |
| `--log-file PATH` | Optional log file path |

### Benchmark CLI (`benchmark` subcommand)

All benchmark CLI actions are under `python -m src benchmark …` (or `rust-verification benchmark …`).

```bash
# List predefined task IDs (tab-separated: id, category/slug, name)
python -m src benchmark list-tasks


# Run a predefined task one or more times.
# The profile supplies model, provider, reasoning, endpoint, and subagent profile.
python -m src benchmark run \
  --task <task_id> \
  --profile <profile_id> \
  --verification-method aeneas \
  --repeat 3 \
  --max-retries 3 \
  --output /path/to/benchmarks

# Override a task's default verification pipeline for this run
python -m src benchmark run \
  --task addition \
  --profile default \
  --verification-method hax \
  --repeat 2

# Use the last selected profile from the Configuration TUI
python -m src benchmark run \
  --task prime \
  --verification-method hax \
  --repeat 5
```

`benchmark run` arguments:

| Argument | Description |
|----------|-------------|
| `--task` | **Required.** Predefined `task_id` (see `benchmark list-tasks`) |
| `--profile` | Provider profile id. If omitted, the last selected profile is used; missing or invalid selections fall back to `default` |
| `--verification-method`, `--method` | Override the task's verification method for this run: `hax` or `aeneas` |
| `--repeat` | Repetitions for the selected profile (default: 1) |
| `--max-retries`, `--retries` | Retries per benchmark step (default: 3) |
| `--output` | Root directory for outputs (default: `<repo>/benchmarks`) |

The CLI intentionally has no `--model`, `--models`, or `--subagent-profile` flags. Model, reasoning effort, provider endpoint, and optional subagent profile are saved in the selected profile. Configure these in the Configuration TUI. The `Subagent profile` dropdown can be set to `Use same profile` or any saved provider profile, enabling combinations such as opus-opus, opus-gpt, or gpt-opus without CLI overrides.

Outputs are laid out under `<output>/<verification_method>/<task_id>/<model_slug>/run_NNN/` with `benchmark.log`, `results/metrics.json`, and `results/pipeline_stages.json`; after repeats, `aggregate.json` is written in the profile model’s batch directory. This keeps Hax and Aeneas runs for the same task/model in separate batches.

`benchmark run` streams SDK message deltas and reasoning/thought deltas live from the main agent, native custom agents, and fallback subagent sessions while preserving the full stream in logs/traces. A completion sound is attempted only for interactive terminals that can play one; otherwise it is skipped silently.

### Comparison reports (`benchmark report`)

Generate bar/box/heatmap-style comparison plots from saved benchmark trees:

```bash
python -m src benchmark report \
  --input /path/to/benchmarks \
  --output /path/to/reports/model-comparison \
  --format png
```

| Argument | Description |
|----------|-------------|
| `--input` | Benchmarks root, a single batch folder, or one run workspace (default: `<repo>/benchmarks`) |
| `--output` | Report output directory (default: `<repo>/reports/model-comparison`) |
| `--tasks` | Optional comma-separated `task_id` filter |
| `--models` | Optional comma-separated model substring / slug filter |
| `--format` | `png`, `svg`, or `both` (default: `png`) |

## Predefined tasks

Tasks live under `examples/tasks/` as `task.yaml` files (category/slug directories). Each task defines metadata such as `task_id`, `name`, `input_type` (`rust_code`, `natural_language`, or `cargo_crate`), `verification_method` (`hax` or `aeneas`), and optional tags or backends.

Use `python -m src benchmark list-tasks` to see installed task IDs.

## Benchmark flow (high level)

1. **Resolve task**: Load a predefined task and materialize inputs into a fresh workspace.
2. **Start controller**: CLI and TUI build a `BenchmarkConfiguration` and call `BenchmarkController.start_with_configuration(...)`.
3. **Run session**: Drive the configured main profile through the selected pipeline (build, tests, hax, Lean, etc.) with only the tools required by that verification method.
4. **Retry or hand off**: Continuous mode uses one long-lived main session and retries incomplete/nonzero Lean runs up to three total attempts. Sequential mode is controller-managed per pipeline task and carries concise state between steps.
5. **Record metrics**: Write `results/metrics.json` and `results/pipeline_stages.json` (pipeline flags, timing, tokens, coverage, scoring helpers).
6. **Aggregate** (CLI batch): After repeats, write `aggregate.json` with success rates, quality metrics, and run references.

## Results layout

- **Per run**: `…/run_NNN/benchmark.log` — full live stream trace, tool events, retries, and controller/session diagnostics.
- **Per run**: `…/run_NNN/results/metrics.json` — structured pipeline, timing, tokens, coverage, and scoring-related fields used by aggregation and reports.
- **Per run**: `…/run_NNN/results/pipeline_stages.json` — stage/tool state used to resume, score, and debug pipeline progress.
- **Per model batch**: `…/<task_id>/<model_slug>/aggregate.json` — summaries over repeats (success semantics, flaky rate, optional quality/efficiency aggregates).

For exact JSON shapes, inspect a completed run under `benchmarks/` or see `src/benchmark/aggregate.py` and reporting loaders under `src/benchmark/reporting/`.

## Notes

- `benchmarks/` holds generated workspaces and metrics, not framework source.
- `examples/` holds predefined tasks; it is not only loose JSON task files.
- `src/models/model_interface.py` remains the shared contract between the benchmark runner and Copilot-backed tooling where applicable.
- The configuration TUI persists model profiles to `.project-config/model_config.json`. If the file has no profiles yet, the app creates one `default` GitHub Copilot profile that uses the Copilot `auto` model.

## Development


### Code formatting

```bash
black src/ tests/
ruff check src/ tests/
```

### Type checking

```bash
mypy src/ tests/
```

### Running tests

```bash
pytest tests/
```
