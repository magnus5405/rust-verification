"""Unified entry point for the Rust verification toolkit.

Launches a small home TUI by default and can also run the benchmark CLI flow.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Button, Footer, Header, Static

from src.models.model_manager import ModelManager
from src.tui.benchmark_interface import BenchmarkApp
from src.benchmark.runner import TaskRunner, load_task_from_json
from src.benchmark.loader.verina import VerinaLoader
from src.tui.config_interface import CopilotConfiguration
from src.utils.logging import get_logger, setup_logging
from src.validators.cargo import CargoValidator
from src.validators.hax import HaxValidator
from src.validators.lean import LeanValidator

logger = get_logger(__name__)


class LauncherApp(App[str | None]):
    """Simple home TUI that routes into the maintained applications."""

    TITLE = "Rust Verification"
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("b", "open_benchmark", "Benchmark"),
        Binding("c", "open_config", "Config"),
    ]

    CSS = """
    Screen {
        align: center middle;
    }
    #home {
        width: 72;
        max-width: 100%;
        height: auto;
        padding: 1 2;
        border: round $primary;
        background: $panel;
    }
    #title {
        margin-bottom: 1;
    }
    #subtitle {
        color: $text-muted;
        margin-bottom: 1;
    }
    .home-button {
        width: 1fr;
        margin-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="home"):
            yield Static("[b]Rust Verification Benchmark Framework[/b]", id="title")
            yield Static(
                "Generating, translating, and validating Rust code using AI agents to generate formal verifications, specifications, and proofs.",
                id="subtitle",
            )
            yield Button("Start Benchmarking", id="open-benchmark", classes="home-button")
            yield Button("Configuration", id="open-config", classes="home-button")
            yield Button("Exit", id="exit-app", classes="home-button")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-benchmark":
            self.exit("benchmark")
            return
        if event.button.id == "open-config":
            self.exit("config")
            return
        self.exit(None)

    def action_open_benchmark(self) -> None:
        self.exit("benchmark")

    def action_open_config(self) -> None:
        self.exit("config")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments for both TUI and CLI flows."""
    parser = argparse.ArgumentParser(
        description="Rust verification launcher, benchmark TUI, and benchmark CLI"
    )
    parser.add_argument(
        "--tui",
        "--benchmark-tui",
        dest="benchmark_tui",
        action="store_true",
        help="Open the benchmark TUI directly",
    )
    parser.add_argument(
        "--config-tui",
        action="store_true",
        help="Open the Copilot configuration TUI directly",
    )
    parser.add_argument(
        "--list-verina",
        action="store_true",
        help="List all Verina benchmark IDs grouped by difficulty",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gpt-4",
        help="Model to use for code generation (default: gpt-4)",
    )
    parser.add_argument(
        "--task",
        type=Path,
        default=None,
        help="Path to the benchmark task JSON file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmark_result.json"),
        help="Path to save the results JSON (default: benchmark_result.json)",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        help="Optional persistent workspace directory",
    )
    parser.add_argument(
        "--validators",
        nargs="+",
        choices=["cargo", "lean", "hax", "all"],
        default=["all"],
        help="Validators to run (default: all)",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging level (default: INFO)",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        help="Optional log file path",
    )
    return parser.parse_args(argv)


def _get_validators(validator_names: list[str]):
    """Return validator instances for the requested names."""
    all_validators = {
        "cargo": CargoValidator(),
        "lean": LeanValidator(),
        "hax": HaxValidator(),
    }

    if "all" in validator_names:
        return list(all_validators.values())

    return [all_validators[name] for name in validator_names]


def _run_launcher() -> int:
    """Run the home TUI until the user chooses to exit."""
    while True:
        selection = LauncherApp().run()
        if selection == "benchmark":
            BenchmarkApp().run()
            continue
        if selection == "config":
            CopilotConfiguration().run()
            continue
        return 0


def _list_verina() -> int:
    """Print Verina benchmark IDs grouped by difficulty."""
    loader = VerinaLoader()
    for diff in ("basic", "advanced"):
        ids = loader.list_ids(difficulty=diff)
        print(f"\n{diff.upper()} ({len(ids)}):")
        for benchmark_id in ids:
            print(f"  {benchmark_id}")
    return 0


async def _run_cli(args: argparse.Namespace) -> int:
    """Run the benchmark pipeline in non-interactive CLI mode."""
    if not args.task:
        raise ValueError("--task is required in CLI mode")

    if not args.client:
        raise ValueError("--client is required in CLI mode")
    
    if not args.model:
        raise ValueError("--model is required in CLI mode")

    setup_logging(
        level=args.log_level,
        log_file=str(args.log_file) if args.log_file else None,
    )

    logger.info("=" * 60)
    logger.info("Rust Verification Benchmark Framework")
    logger.info("=" * 60)
    logger.info("Loading task from: %s", args.task)

    if not args.task.exists():
        logger.error("Task file not found: %s", args.task)
        return 1

    task = load_task_from_json(args.task)
    logger.info("Loaded task: %s (difficulty: %s)", task.id, task.difficulty.value)

    modelManager = ModelManager(logger)

    if args.client not in modelManager.get_available_clients():
        logger.error("Client '%s' is not available. Available clients: %s", args.client, modelManager.get_available_clients())
        return 1
    
    if args.model not in modelManager.get_available_models(args.client):
        logger.error("Model '%s' is not available for client '%s'. Available models: %s", args.model, args.client, modelManager.get_available_models(args.client))
        return 1

    if args.workspace:
        workspace = modelManager.createWorkspace(name=args.workspace.name, input_type="file", overwrite=False)
        logger.info("Using workspace: %s", workspace.path)
    else:
        workspace = None
        logger.info("No workspace specified, using temporary in-memory workspace")

    validators = _get_validators(args.validators)
    runner = TaskRunner(
        modelManager = modelManager,
        client_name = args.client,
        model_name = args.model,
        validators=validators,
        workspace_dir=args.workspace,
    )

    logger.info("Using %d validators: %s", len(validators), [v.name for v in validators])
    logger.info("Starting benchmark execution...")
    result = await runner.run_task(task)

    logger.info("Saving results to: %s", args.output)
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(result.to_dict(), handle, indent=2)

    logger.info("=" * 60)
    logger.info("Benchmark Results Summary")
    logger.info("=" * 60)
    logger.info("Task ID: %s", result.task_id)
    logger.info("Model: %s", result.model_name)
    logger.info("Total Time: %.2fs", result.total_time)
    logger.info("Generation Time: %.2fs", result.artifacts.generation_time)
    logger.info("Success: %s", result.success)

    if result.artifacts.token_usage:
        logger.info("Token Usage: %s", result.artifacts.token_usage)

    logger.info("Validation Results:")
    for validation_result in result.validation_results:
        logger.info(
            "  %s %s: %s (%.2fs)",
            (
                "✓"
                if validation_result.status.value == "passed"
                else "✗" if validation_result.status.value == "failed" else "○"
            ),
            validation_result.validator_name,
            validation_result.status.value,
            validation_result.execution_time,
        )

    logger.info("=" * 60)
    return 0 if result.success else 1


def main(argv: list[str] | None = None) -> int:
    """Run the requested interface or benchmark mode."""
    args = parse_args(argv)

    if args.config_tui:
        CopilotConfiguration().run()
        return 0

    if args.benchmark_tui:
        BenchmarkApp().run()
        return 0

    if args.list_verina:
        return _list_verina()

    if args.task:
        return asyncio.run(_run_cli(args))

    return _run_launcher()
