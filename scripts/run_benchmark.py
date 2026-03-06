"""CLI script for running benchmarks."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.benchmarks.task_runner import TaskRunner, load_task_from_json
from src.copilot.client import CopilotClient
from src.utils.logging import setup_logging, get_logger
from src.validators.cargo import CargoValidator
from src.validators.lean import LeanValidator
from src.validators.verus import VerusValidator
from src.validators.hax import HaxValidator
from src.validators.aeneas import AeneasValidator

logger = get_logger(__name__)


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Run AI model benchmarks for Rust code generation and verification"
    )

    parser.add_argument(
        "--tui",
        action="store_true",
        help="Launch the interactive benchmark TUI instead of CLI mode",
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
        choices=["cargo", "lean", "verus", "hax", "aeneas", "all"],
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
    
    return parser.parse_args()


def get_validators(validator_names):
    """Get validator instances based on names."""
    all_validators = {
        "cargo": CargoValidator(),
        "lean": LeanValidator(),
        "verus": VerusValidator(),
        "hax": HaxValidator(),
        "aeneas": AeneasValidator(),
    }
    
    if "all" in validator_names:
        return list(all_validators.values())
    
    return [all_validators[name] for name in validator_names]


async def main():
    """Main entry point."""
    args = parse_args()

    # --tui mode
    if args.tui:
        from src.benchmarks.tui import BenchmarkApp
        BenchmarkApp().run()
        return

    # --list-verina mode
    if args.list_verina:
        from src.benchmarks.verina_loader import VerinaLoader
        loader = VerinaLoader()
        for diff in ("basic", "advanced"):
            ids = loader.list_ids(difficulty=diff)
            print(f"\n{diff.upper()} ({len(ids)}):")
            for bid in ids:
                print(f"  {bid}")
        return

    # Classic CLI — require --task
    if not args.task:
        print("Error: --task is required in CLI mode. Use --tui for interactive mode.")
        sys.exit(1)
    
    # Setup logging
    setup_logging(
        level=args.log_level,
        log_file=str(args.log_file) if args.log_file else None,
    )
    
    logger.info("=" * 60)
    logger.info("Rust Verification Benchmark Framework")
    logger.info("=" * 60)
    
    # Load task
    logger.info(f"Loading task from: {args.task}")
    if not args.task.exists():
        logger.error(f"Task file not found: {args.task}")
        sys.exit(1)
    
    task = load_task_from_json(args.task)
    logger.info(f"Loaded task: {task.id} (difficulty: {task.difficulty.value})")
    
    # Initialize model
    logger.info(f"Initializing model: {args.model}")
    model = CopilotClient(model_name=args.model)
    
    # Get validators
    validators = get_validators(args.validators)
    logger.info(f"Using {len(validators)} validators: {[v.name for v in validators]}")
    
    # Create task runner
    runner = TaskRunner(
        model=model,
        validators=validators,
        workspace_dir=args.workspace,
    )
    
    # Run benchmark
    logger.info("Starting benchmark execution...")
    result = await runner.run_task(task)
    
    # Save results
    logger.info(f"Saving results to: {args.output}")
    with open(args.output, "w") as f:
        json.dump(result.to_dict(), f, indent=2)
    
    # Print summary
    logger.info("=" * 60)
    logger.info("Benchmark Results Summary")
    logger.info("=" * 60)
    logger.info(f"Task ID: {result.task_id}")
    logger.info(f"Model: {result.model_name}")
    logger.info(f"Total Time: {result.total_time:.2f}s")
    logger.info(f"Generation Time: {result.artifacts.generation_time:.2f}s")
    logger.info(f"Success: {result.success}")
    
    if result.artifacts.token_usage:
        logger.info(f"Token Usage: {result.artifacts.token_usage}")
    
    logger.info("\nValidation Results:")
    for vr in result.validation_results:
        status_emoji = "✓" if vr.status.value == "passed" else "✗" if vr.status.value == "failed" else "○"
        logger.info(f"  {status_emoji} {vr.validator_name}: {vr.status.value} ({vr.execution_time:.2f}s)")
    
    logger.info("=" * 60)
    
    # Exit with appropriate code
    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    asyncio.run(main())
