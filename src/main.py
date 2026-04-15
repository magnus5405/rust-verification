"""Unified entry point for the Rust verification toolkit.

Launches a small home TUI by default. Supports ``benchmark run`` for repeated
task-definition benchmarks and ``benchmark report`` for comparison plots
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Button, Footer, Header, Static

from src.agent import CopilotClientImpl
from src.models.model_interface import SDKClientKind
from src.models.model_manager import ModelManager
from src.benchmark.aggregate import aggregate_batch, write_aggregate_json
from src.benchmark.cli_pretty import (
    format_pretty_meta_line,
    format_reasoning_label,
    format_run_detail_lines,
    run_passed,
    run_with_braille_spinner,
)
from src.benchmark.lean_retry import (
    MAX_LEAN_AGENT_TURNS,
    lake_failure_excerpt,
    lean_build_success,
    load_run_metrics,
    retry_prompt_after_failed_lean,
)
from src.benchmark.benchmark_session import (
    HeadlessBenchmarkBridge,
    make_specialist_runner,
    run_copilot_benchmark_session,
)
from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_predefined,
)
from src.benchmark.workspace import BENCHMARKS_ROOT, BenchmarkWorkspace
from src.models.instructions.prompt import (
    NATURAL_LANGUAGE_PROMPT_HAX as _NATURAL_LANGUAGE_PROMPT_HAX,
    RUST_CODE_PROMPT_HAX as _RUST_CODE_PROMPT_HAX,
    NATURAL_LANGUAGE_PROMPT_AENEAS as _NATURAL_LANGUAGE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_AENEAS as _RUST_CODE_PROMPT_AENEAS
)
from src.tui.benchmark_interface import BenchmarkApp
from src.tui.report_interface import ReportApp
from src.utils.logging import get_logger, setup_logging
from src.tui.config_interface import SDKConfiguration

logger = get_logger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Backwards-compatible aliases for tests and internal call sites
_MAX_AGENT_TURNS_PER_RUN = MAX_LEAN_AGENT_TURNS
_load_run_metrics = load_run_metrics
_lean_build_success = lean_build_success
_lake_failure_excerpt = lake_failure_excerpt
_retry_prompt_after_failed_lean = retry_prompt_after_failed_lean


def _load_copilot_reasoning() -> str | None:
    cfg_path = Path(__file__).resolve().parent / "copilot" / "config.yaml"
    if not cfg_path.is_file():
        return None
    try:
        import yaml

        with open(cfg_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        r = data.get("reasoning_effort")
        return str(r) if r else None
    except Exception:
        return None


def _sanitize_model_slug(model: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", model.strip()).strip("_")
    return s or "model"


def _next_run_index(batch_dir: Path) -> int:
    """Return the next run index for directories named ``run_###`` in *batch_dir*."""
    if not batch_dir.exists():
        return 1

    run_pattern = re.compile(r"^run_(\d+)$")
    highest_seen = 0
    for child in batch_dir.iterdir():
        if not child.is_dir():
            continue
        match = run_pattern.match(child.name)
        if not match:
            continue
        highest_seen = max(highest_seen, int(match.group(1)))

    return highest_seen + 1


_REASONING_PRIORITY: dict[str, int] = {
    "none": 0,
    "minimal": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
}


def _reasoning_rank(effort: str) -> tuple[int, str]:
    """Return a sortable rank for reasoning effort labels."""
    normalized = effort.strip().lower()
    return (_REASONING_PRIORITY.get(normalized, -1), normalized)


def _pick_highest_reasoning_effort(
    supported_efforts: list[str],
    default_effort: str | None,
) -> str | None:
    """Choose the highest available reasoning effort for a model."""
    normalized = [e.strip() for e in supported_efforts if isinstance(e, str) and e.strip()]
    if normalized:
        return max(normalized, key=_reasoning_rank)
    if isinstance(default_effort, str) and default_effort.strip():
        return default_effort.strip()
    return None


def _status_label(session_error: str | None) -> str:
    if not session_error:
        return "ok"
    if "timeout" in session_error.lower():
        return "timeout"
    return "error"


def _flag(value: Any) -> str:
    if isinstance(value, bool):
        return "Y" if value else "N"
    return "-"


def _fmt_float(value: Any, digits: int = 3) -> str:
    if isinstance(value, (int, float)):
        return f"{float(value):.{digits}f}"
    return "-"


def _fmt_int(value: Any) -> str:
    if isinstance(value, int):
        return str(value)
    return "-"


def _format_run_summary(
    workspace: Path,
    *,
    elapsed_seconds: float,
    session_error: str | None,
) -> str:
    """Return a compact one-line summary for a benchmark run."""
    data = _load_run_metrics(workspace)
    status = _status_label(session_error)
    if not data:
        if session_error:
            return f"status={status} t={elapsed_seconds:.1f}s metrics=missing err={session_error}"
        return f"status={status} t={elapsed_seconds:.1f}s metrics=missing"

    pipeline = data.get("pipeline") or {}
    scoring = data.get("scoring") or {}
    coverage = data.get("coverage") or {}
    tokens = data.get("tokens") or {}
    lean = data.get("lean") or {}

    summary = (
        f"status={status} t={elapsed_seconds:.1f}s "
        f"steps[b:{_flag(pipeline.get('build_passed'))} "
        f"t:{_flag(pipeline.get('tests_passed_once'))} "
        f"h:{_flag(pipeline.get('hax_passed'))} "
        f"l:{_flag(pipeline.get('lake_passed'))}] "
        f"lean:{_flag(lean.get('lean_valid'))} "
        f"q={_fmt_float(scoring.get('quality'))} "
        f"s={_fmt_float(scoring.get('score'))} "
        f"cov={_fmt_float(coverage.get('coverage'))} "
        f"tok={_fmt_int(tokens.get('tokens_total'))}"
    )
    if session_error:
        summary += f" err={session_error}"
    return summary


class LauncherApp(App[str | None]):
    """Simple home TUI that routes into the maintained applications."""

    TITLE = "Rust Verification"
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("b", "open_benchmark", "Benchmark"),
        Binding("r", "open_report", "Reports"),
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
            yield Button("Reports / Graphs", id="open-report", classes="home-button")
            yield Button("Configuration", id="open-config", classes="home-button")
            yield Button("Exit", id="exit-app", classes="home-button")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-benchmark":
            self.exit("benchmark")
            return
        if event.button.id == "open-report":
            self.exit("report")
            return
        if event.button.id == "open-config":
            self.exit("config")
            return
        self.exit(None)

    def action_open_benchmark(self) -> None:
        self.exit("benchmark")

    def action_open_config(self) -> None:
        self.exit("config")

    def action_open_report(self) -> None:
        self.exit("report")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rust verification launcher, benchmark TUI, and benchmark CLI"
    )
    parser.add_argument(
        "--benchmark-tui",
        dest="benchmark_tui",
        action="store_true",
        help="Open the benchmark TUI directly",
    )
    parser.add_argument(
        "--report-tui",
        action="store_true",
        help="Open the benchmark reporting TUI directly",
    )
    parser.add_argument(
        "--config-tui",
        action="store_true",
        help="Open the Copilot configuration TUI directly",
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
    
    parser.add_argument(
        "--method",
        choices=["hax", "aeneas"],
        default="aeneas",
        help="Verification method (default: aeneas)",
    )

    sub = parser.add_subparsers(dest="command")
    bench = sub.add_parser("benchmark", help="Predefined task benchmarks (CLI)")
    bench_sub = bench.add_subparsers(dest="bench_command", required=True)

    run_p = bench_sub.add_parser("run", help="Run task definition one or more times")
    run_p.add_argument("--task", type=str, required=True, help="Predefined task_id")
    run_p.add_argument(
        "--model",
        type=str,
        default=None,
        help="Single model name (use with --models for multiple)",
    )
    run_p.add_argument(
        "--models",
        type=str,
        default=None,
        help="Comma-separated model names (overrides --model when set)",
    )
    run_p.add_argument("--repeat", type=int, default=1, help="Repeat count per model")
    run_p.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output root directory (default: <repo>/benchmarks)",
    )

    bench_sub.add_parser("list-tasks", help="List predefined task IDs")

    report_p = bench_sub.add_parser(
        "report", help="Generate model/task comparison plots from saved results"
    )
    report_p.add_argument(
        "--input",
        type=Path,
        default=BENCHMARKS_ROOT,
        help="Benchmarks root, batch directory, or single run workspace (default: <repo>/benchmarks)",
    )
    report_p.add_argument(
        "--output",
        type=Path,
        default=_REPO_ROOT / "reports" / "model-comparison",
        help="Report output directory",
    )
    report_p.add_argument(
        "--tasks",
        type=str,
        default=None,
        help="Comma-separated task_id filter",
    )
    report_p.add_argument(
        "--models",
        type=str,
        default=None,
        help="Comma-separated model substring / slug filter",
    )
    report_p.add_argument(
        "--format",
        choices=["png", "svg", "both"],
        default="png",
        help="Image format for figures (default: png)",
    )

    return parser.parse_args(argv)


def _run_launcher() -> int:
    while True:
        selection = LauncherApp().run()
        if selection == "benchmark":
            BenchmarkApp().run()
            continue
        if selection == "report":
            ReportApp().run()
            continue
        if selection == "config":
            SDKConfiguration().run()
            continue
        return 0


def _run_benchmark_report(args: argparse.Namespace) -> int:
    from src.benchmark.reporting.report import ReportConfig, generate_report

    task_filters = [t.strip() for t in args.tasks.split(",") if t.strip()] if args.tasks else None
    model_filters = (
        [m.strip() for m in args.models.split(",") if m.strip()] if args.models else None
    )
    cfg = ReportConfig(
        input_paths=[args.input.expanduser().resolve()],
        output_dir=args.output.expanduser().resolve(),
        task_filters=task_filters,
        model_filters=model_filters,
        formats=args.format,
    )
    res = generate_report(cfg)
    for w in res.warnings:
        logger.warning("%s", w)
    logger.info("Report outputs under %s", cfg.output_dir)
    return 0 if res.ok else 1


def _list_tasks() -> int:
    loader = PredefinedTaskLoader()
    for t in loader.list_tasks():
        print(f"{t.task_id}\t{t.category}/{t.slug}\t{t.name}")
    return 0


def _user_prompt_for_task(workspace: Path, task) -> tuple[str, str]:
    if task.input_type in ("rust_code", "cargo_crate"):
        if task.method == "hax":
            system_prompt = _RUST_CODE_PROMPT_HAX.format(max_retries=3)
        elif task.method == "aeneas":
            system_prompt = _RUST_CODE_PROMPT_AENEAS.format(max_retries=3)
        else:  
            logger.warning("Unknown task method '%s', defaulting to Aeneas prompts", task.method)
            system_prompt = _RUST_CODE_PROMPT_AENEAS.format(max_retries=3)
        user_prompt = "The Rust code has been written to src/lib.rs. Begin the pipeline."
        return system_prompt, user_prompt
    if task.input_type == "natural_language":
        if task.method == "hax":
            system_prompt = _NATURAL_LANGUAGE_PROMPT_HAX.format(max_retries=3)
        elif task.method == "aeneas":
            system_prompt = _NATURAL_LANGUAGE_PROMPT_AENEAS.format(max_retries=3)
        else:
            logger.warning("Unknown task method '%s', defaulting to Aeneas prompts", task.method)
            system_prompt = _NATURAL_LANGUAGE_PROMPT_AENEAS.format(max_retries=3)
    body = (workspace / "input.rs").read_text(encoding="utf-8")
    user_prompt = f"Problem description:\n\n{body}"
    return system_prompt, user_prompt


async def _benchmark_run_async(args: argparse.Namespace) -> int:
    try:
        from dotenv import load_dotenv

        load_dotenv(_REPO_ROOT / ".env")
    except ImportError:
        pass

    if not os.environ.get("GITHUB_TOKEN"):
        logger.error("GITHUB_TOKEN is required for benchmark run")
        return 1

    loader = PredefinedTaskLoader()
    try:
        task = loader.resolve(args.task.strip())
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 1

    if args.models:
        models = [m.strip() for m in args.models.split(",") if m.strip()]
    elif args.model:
        models = [args.model.strip()]
    else:
        logger.error("Provide --model or --models")
        return 1

    if args.repeat < 1:
        logger.error("--repeat must be >= 1")
        return 1

    pretty_mode = args.repeat > 1 and sys.stdout.isatty()

    out_root = (args.output or (_REPO_ROOT / "benchmarks")).resolve()
    configured_reasoning = _load_copilot_reasoning()
    pipeline_mode = pipeline_mode_for_predefined(task)

    copilot_logger = logging.getLogger("src.agent.sdk.copilot")
    prev_copilot_level: int | None = None
    if pretty_mode:
        prev_copilot_level = copilot_logger.level
        copilot_logger.setLevel(logging.WARNING)

    exit_code = 0
    
    model_manager = ModelManager(lambda msg: logger.debug("%s", msg))
    copilot_adapter = model_manager._clients.get("copilot")
    if copilot_adapter is None:
        logger.error("Copilot backend is not available (check ClientLoader / GITHUB_TOKEN).")
        return 1
    copilot_impl = getattr(copilot_adapter, "_impl", None)
    if not isinstance(copilot_impl, CopilotClientImpl):
        logger.error("Copilot adapter is missing the expected implementation.")
        return 1

    try:
        await copilot_impl.start()
        if pretty_mode:
            print()
            print("Copilot SDK started and authenticated")
            print()

        benchmark_started_monotonic = time.monotonic()
        model_options_by_id: dict[str, tuple[list[str], str | None]] = {}
        try:
            for option in await copilot_impl.list_models():
                model_options_by_id[option.id] = (
                    list(option.supported_reasoning_efforts),
                    option.default_reasoning_effort,
                )
        except Exception as exc:
            logger.warning("Failed to discover model reasoning capabilities: %s", exc)

        for model in models:
            supported_efforts, default_effort = model_options_by_id.get(model, ([], None))
            reasoning = _pick_highest_reasoning_effort(supported_efforts, default_effort)
            if reasoning is None:
                reasoning = configured_reasoning
            log_effort = (
                "Using reasoning effort for model %s: %s",
                model,
                reasoning if reasoning else "<none>",
            )
            if pretty_mode:
                logger.debug(*log_effort)
            else:
                logger.info(*log_effort)

            slug = _sanitize_model_slug(model)
            batch_dir = out_root / task.task_id / slug
            run_dirs: list[Path] = []
            next_run_index = _next_run_index(batch_dir)
            for i in range(args.repeat):
                run_name = f"run_{next_run_index + i:03d}"
                if not pretty_mode:
                    logger.info(
                        "[%s | %s] %s start (%d/%d)",
                        task.task_id,
                        model,
                        run_name,
                        i + 1,
                        args.repeat,
                    )
                ws_mgr = BenchmarkWorkspace(base_dir=batch_dir)
                ws = ws_mgr.create(run_name, input_type=task.input_type)
                PredefinedTaskLoader.materialize(ws, task)
                system_prompt, user_prompt = _user_prompt_for_task(ws, task)

                log_path = ws / "benchmark.log"
                log_f = open(log_path, "w", encoding="utf-8")

                def _bench_log_write(text: str) -> None:
                    log_f.write(text)
                    log_f.flush()

                pipeline_step_holder = [1]

                def _on_pipeline_step(step_index: int) -> None:
                    pipeline_step_holder[0] = step_index

                bridge = HeadlessBenchmarkBridge(on_pipeline_step=_on_pipeline_step)

                def _specialist_bench_line(line: str) -> None:
                    _bench_log_write(line + "\n")

                specialist = make_specialist_runner(
                    SDKClientKind.COPILOT_CLIENT,
                    model_manager,
                    model_id=model,
                    reasoning=reasoning,
                    bench_log=_specialist_bench_line,
                )

                def _tool_line(line: str) -> None:
                    _bench_log_write(line + ("\n" if not line.endswith("\n") else ""))

                t0 = time.monotonic()

                def _on_lean_retry(completed_turn: int, max_turns: int) -> None:
                    logger.warning(
                        "[%s | %s] %s lean_build_success=false after turn %d/%d; retrying",
                        task.task_id,
                        model,
                        run_name,
                        completed_turn,
                        max_turns,
                    )

                bench_coro = run_copilot_benchmark_session(
                    modelManager=model_manager,
                    sdk=SDKClientKind.COPILOT_CLIENT,
                    workspace=ws,
                    workspace_mgr=ws_mgr,
                    pipeline_mode=pipeline_mode,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    model_id=model,
                    reasoning=reasoning,
                    task_definition_id=task.task_id,
                    specialist_runner=specialist,
                    on_tool_output=_tool_line,
                    stream_bridge=bridge,
                    running_started_at=t0,
                    bench_log_write=_bench_log_write,
                    lean_retry_max_turns=MAX_LEAN_AGENT_TURNS,
                    on_lean_retry=_on_lean_retry,
                )
                run_label = f"[{run_name}]"
                if pretty_mode:
                    pretty_title = task.name.strip() if task.name else task.task_id
                    meta = format_pretty_meta_line(
                        pipeline_mode, models, task.task_id, args.repeat
                    )
                    outcome = await run_with_braille_spinner(
                        bench_coro,
                        title=pretty_title,
                        meta_line=meta,
                        model=model,
                        run_index=i + 1,
                        repeat_total=args.repeat,
                        run_label=run_label,
                        get_stage=lambda: pipeline_step_holder[0],
                        benchmark_started_monotonic=benchmark_started_monotonic,
                        run_started_monotonic=t0,
                        log_path=log_path,
                    )
                else:
                    outcome = await bench_coro
                run_elapsed_seconds = time.monotonic() - t0
                log_f.close()
                run_dirs.append(ws)

                metrics_data = load_run_metrics(ws)
                summary_line = _format_run_summary(
                    ws,
                    elapsed_seconds=run_elapsed_seconds,
                    session_error=outcome.session_error,
                )
                if pretty_mode:
                    passed = run_passed(metrics_data, outcome.session_error)
                    rl = format_reasoning_label(reasoning)
                    if passed:
                        print(f"✓ Ran `{model}` : `{rl}` ({i + 1}/{args.repeat}) {run_label}")
                    else:
                        print(
                            f"✗ Failed `{model}` : `{rl}` ({i + 1}/{args.repeat}) {run_label}"
                        )
                    tok = metrics_data.get("tokens", {}) if metrics_data else {}
                    tok_n = tok.get("tokens_total") if isinstance(tok, dict) else None
                    tok_int = int(tok_n) if isinstance(tok_n, (int, float)) else 0
                    print(
                        f"Finished in {int(round(run_elapsed_seconds))} seconds "
                        f"using {tok_int} tokens."
                    )
                    for line in format_run_detail_lines(metrics_data):
                        print(line)
                    print()
                else:
                    logger.info(
                        "[%s | %s] %s done (%d/%d): %s",
                        task.task_id,
                        model,
                        run_name,
                        i + 1,
                        args.repeat,
                        summary_line,
                    )
                if outcome.session_error:
                    logger.warning("Run %s model %s: %s", run_name, model, outcome.session_error)
                    exit_code = 1

            payload = aggregate_batch(
                task_id=task.task_id,
                model=model,
                input_type=task.input_type,
                batch_dir=batch_dir,
                run_dirs=run_dirs,
            )
            write_aggregate_json(batch_dir, payload)
            if pretty_mode:
                logger.debug("Wrote %s", batch_dir / "aggregate.json")
            else:
                logger.info("Wrote %s", batch_dir / "aggregate.json")

        if pretty_mode:
            print("Benchmark finished.")
    finally:
        if prev_copilot_level is not None:
            copilot_logger.setLevel(prev_copilot_level)
        await copilot_impl.stop()

    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.config_tui:
        SDKConfiguration().run()
        return 0

    if args.benchmark_tui:
        BenchmarkApp().run()
        return 0

    if args.report_tui:
        ReportApp().run()
        return 0

    setup_logging(
        level=args.log_level,
        log_file=str(args.log_file) if args.log_file else None,
    )

    if args.command == "benchmark":
        if args.bench_command == "list-tasks":
            return _list_tasks()
        if args.bench_command == "run":
            return asyncio.run(_benchmark_run_async(args))
        if args.bench_command == "report":
            return _run_benchmark_report(args)

    return _run_launcher()


if __name__ == "__main__":
    raise SystemExit(main())
