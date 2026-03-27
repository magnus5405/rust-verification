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

The maintained runtime has these main parts:

- `src/main.py`: unified entry point. With no subcommand, it opens a home TUI where you can launch the benchmark TUI, the reporting TUI, or the Copilot config TUI.
- `src/benchmark/`: predefined tasks, workspaces, Verina support, Copilot-driven benchmark sessions, per-run metrics, batch aggregation, and the benchmark TUI.
- `src/benchmark/reporting/`: discovery of saved runs, comparison plots, and `benchmark report` / reporting TUI output.
- `src/copilot/`: Copilot SDK integration, config persistence, and the config TUI.

Verification stages (build, tests, hax, Lean, and related scoring) run inside the benchmark session and are reflected in each run’s `results/metrics.json`, not via a separate validator CLI.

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
examples/             # Predefined tasks under examples/tasks/, Verina dataset, sample inputs
reports/              # Default output root for `benchmark report` (created as needed)
tests/                # Split by area: benchmark/, agent/, devcontainer/
```

## Installation

### Prerequisites

- Docker with the repository opened in the provided devcontainer
- Python 3.11 or higher inside the container
- A `GITHUB_TOKEN` environment variable (or `.env`) for **benchmark runs** that call Copilot

### Setup

Use the devcontainer environment. The container already has all dependencies installed.

> Do not create a local `.venv` in the repository!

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

For Copilot-backed benchmarks, also set `GITHUB_TOKEN` (see your team’s docs for required Copilot/scopes).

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

# List Verina benchmark IDs by difficulty
python -m src benchmark list-verina

# Run a predefined task one or more times (requires GITHUB_TOKEN)
python -m src benchmark run \
  --task <task_id> \
  --model <model_name> \
  --repeat 3 \
  --output /path/to/benchmarks

# Same with multiple models (comma-separated; overrides --model)
python -m src benchmark run \
  --task <task_id> \
  --models model-a,model-b \
  --repeat 1
```

`benchmark run` arguments:

| Argument | Description |
|----------|-------------|
| `--task` | **Required.** Predefined `task_id` (see `benchmark list-tasks`) |
| `--model` | Single model name |
| `--models` | Comma-separated models; if set, overrides `--model` |
| `--repeat` | Repetitions per model (default: 1) |
| `--output` | Root directory for outputs (default: `<repo>/benchmarks`) |

Outputs are laid out under `<output>/<task_id>/<model_slug>/run_NNN/` with `results/metrics.json` and logs; after each model’s repeats, `aggregate.json` is written in the model’s batch directory.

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

Tasks live under `examples/tasks/` as `task.yaml` files (category/slug directories). Each task defines metadata such as `task_id`, `name`, `input_type` (`rust_code`, `natural_language`, or `cargo_crate`), and optional tags or backends.

Use `python -m src benchmark list-tasks` to see installed task IDs.

## Benchmark flow (high level)

1. **Resolve task**: Load a predefined task and materialize inputs into a fresh workspace.
2. **Run session**: Drive the Copilot agent through the configured pipeline (build, tests, hax, Lean, etc.).
3. **Record metrics**: Write `results/metrics.json` (pipeline flags, timing, tokens, coverage, scoring helpers).
4. **Aggregate** (CLI batch): After repeats, write `aggregate.json` with success rates, quality metrics, and run references.

## Results layout

- **Per run**: `…/run_NNN/results/metrics.json` — structured pipeline, timing, tokens, coverage, and scoring-related fields used by aggregation and reports.
- **Per model batch**: `…/<task_id>/<model_slug>/aggregate.json` — summaries over repeats (success semantics, flaky rate, optional quality/efficiency aggregates).

For exact JSON shapes, inspect a completed run under `benchmarks/` or see `src/benchmark/aggregate.py` and reporting loaders under `src/benchmark/reporting/`.

## Notes

- `benchmarks/` holds generated workspaces and metrics, not framework source.
- `examples/` holds predefined tasks and the Verina dataset; it is not only loose JSON task files.
- `src/models/model_interface.py` remains the shared contract between the benchmark runner and Copilot-backed tooling where applicable.

## Development

### Running tests

```bash
pytest tests/
```

### Code formatting

```bash
black src/ tests/
ruff check src/ tests/
```

### Type checking

```bash
mypy src/
```

## Dependency automation

Dependabot is configured in `.github/dependabot.yml` and runs weekly for:

- Docker image dependencies in `.devcontainer/Dockerfile`
- Python dependencies from `requirements.txt` and `pyproject.toml`
- GitHub Actions workflow dependencies

Dependabot pull requests are labeled for easier review and grouped by ecosystem. For devcontainer dependency updates, `.github/workflows/build-devcontainer.yml` runs on pull requests to rebuild and verify the image, then publishes the devcontainer image to GHCR after changes are merged to `main`.

## Current limitations

- Full Copilot/SDK behavior depends on GitHub token and product access.
- Pipeline stages expect a capable devcontainer (Rust, Lean, hax, etc.) where those steps are enabled.
- Primary UX is TUIs plus CLI; there is no separate web app in this repo.
- No central database for historical results (files under `benchmarks/` and generated reports).

## Future enhancements

- Deeper Copilot SDK integration and configuration surfaces
- More predefined tasks and automation around dataset ingestion
- Richer reporting and historical tracking
- Optional distributed or queued execution
