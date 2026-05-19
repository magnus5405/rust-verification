"""Unified entry point for the Rust verification toolkit.

Launches a small home TUI by default. Supports ``benchmark run`` for repeated
task-definition benchmarks and ``benchmark report`` for comparison plots
"""
# mypy: ignore-errors


from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import re
import sys
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Callable, Iterator

from src.benchmark.orchestration.benchmark_configuration import BenchmarkConfigurationFactory
from src.models.config.config import SettingsManager
from src.benchmark.aggregate import aggregate_batch, write_aggregate_json
from src.benchmark.cli_pretty import (
    format_pretty_meta_line,
    format_reasoning_label,
    format_run_detail_lines,
    run_passed,
    run_with_braille_spinner,
)
from src.benchmark.orchestration.benchmark_controller import (
    BenchmarkController,
)
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.benchmark.orchestration.benchmark_session import HeadlessBenchmarkBridge
from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_predefined,
)
from src.benchmark.workspace import (
    BENCHMARKS_ROOT,
    BenchmarkWorkspace,
    benchmark_name_validation_error,
)
from src.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Backwards-compatible aliases for tests and internal call sites
_MAX_AGENT_TURNS_PER_RUN = 1
_DEFAULT_TUI_LOG_PATH = BENCHMARKS_ROOT / "tui-runtime.log"

_LoggingExcInfo = (
    tuple[type[BaseException], BaseException, TracebackType | None] | tuple[None, None, None]
)


def _load_run_metrics(workspace: Path) -> dict[str, Any] | None:
    metrics_path = workspace / "results" / "metrics.json"
    try:
        payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _logging_exc_info(
    exc_type: type[BaseException] | None,
    exc_value: BaseException | None,
    exc_traceback: TracebackType | None,
) -> _LoggingExcInfo:
    """Normalize exception triples to a shape accepted by ``logging`` typing."""
    if exc_type is None or exc_value is None:
        return (None, None, None)
    return (exc_type, exc_value, exc_traceback)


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


if TYPE_CHECKING:
    from src.tui.app import RootTuiApp as LauncherApp
else:

    class LauncherApp:
        """Lazy proxy for the root launcher app used by tests and legacy imports."""

        def __new__(cls, *args, **kwargs):
            from src.tui.app import RootTuiApp

            return RootTuiApp(*args, **kwargs)

# Export LauncherApp for external imports
LauncherApp = LauncherApp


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

    sub = parser.add_subparsers(dest="command")
    bench = sub.add_parser("benchmark", help="Predefined task benchmarks (CLI)")
    bench_sub = bench.add_subparsers(dest="bench_command", required=True)

    run_p = bench_sub.add_parser("run", help="Run task definition one or more times")
    run_p.add_argument("--task", type=str, required=True, help="Predefined task_id")
    run_p.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Provider profile to use (default: last selected profile)",
    )
    run_p.add_argument(
        "--verification-method",
        "--method",
        dest="verification_method",
        choices=["hax", "aeneas"],
        default=None,
        help="Override the task's verification method for this run",
    )
    run_p.add_argument("--repeat", type=int, default=1, help="Repeat count per model")
    run_p.add_argument(
        "--max-retries",
        "--retries",
        dest="max_retries",
        type=int,
        default=3,
        help="Retry count per benchmark step (default: 3)",
    )
    run_p.add_argument(
        "--sequential",
        action="store_true",
        default=False,
        help="Use sequential turn type instead of continuous (default: continuous)",
    )
    run_p.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output root directory (default: <repo>/benchmarks)",
    )

    run_p.add_argument(
        "--override-directory",
        type=Path,
        default=None,
        help="(For debugging) Override the benchmark directory for this run, ignoring the usual structure and run numbering. (default: None)",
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
    _run_root_tui()
    return 0


@contextlib.contextmanager
def _tui_runtime_logging(
    *,
    level: str = "INFO",
    log_file: Path | None = None,
) -> Iterator[Path]:
    target = (log_file or _DEFAULT_TUI_LOG_PATH).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    setup_logging(
        level=level,
        log_file=str(target),
        stream_to_stdout=False,
        force=True,
    )
    logging.captureWarnings(True)
    runtime_logger = logging.getLogger("tui.runtime")
    previous_excepthook = sys.excepthook
    previous_threading_excepthook = threading.excepthook
    previous_unraisablehook = getattr(sys, "unraisablehook", None)

    def _log_uncaught_exception(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: TracebackType | None,
    ) -> None:
        runtime_logger.exception(
            "Uncaught exception in TUI runtime",
            exc_info=_logging_exc_info(exc_type, exc_value, exc_traceback),
        )

    def _log_thread_exception(args: threading.ExceptHookArgs) -> None:
        runtime_logger.exception(
            "Uncaught thread exception in TUI runtime thread=%s",
            getattr(args.thread, "name", "<unknown>"),
            exc_info=_logging_exc_info(args.exc_type, args.exc_value, args.exc_traceback),
        )

    def _log_unraisable(unraisable: Any) -> None:
        if getattr(unraisable, "exc_value", None) is not None:
            runtime_logger.exception(
                "Unraisable exception in TUI runtime: %s",
                getattr(unraisable, "err_msg", "unraisable exception"),
                exc_info=_logging_exc_info(
                    type(unraisable.exc_value),
                    unraisable.exc_value,
                    unraisable.exc_traceback,
                ),
            )
        else:
            runtime_logger.error(
                "Unraisable exception in TUI runtime: %s",
                getattr(unraisable, "err_msg", "unraisable exception"),
            )

    with target.open("a", encoding="utf-8", buffering=1) as stderr_log:
        with contextlib.redirect_stderr(stderr_log):
            sys.excepthook = _log_uncaught_exception
            threading.excepthook = _log_thread_exception
            if previous_unraisablehook is not None:
                sys.unraisablehook = _log_unraisable
            runtime_logger.info("=== TUI runtime started ===")
            runtime_logger.info("Logging warnings/errors to %s", target)
            try:
                yield target
            finally:
                runtime_logger.info("=== TUI runtime ended ===")
                sys.excepthook = previous_excepthook
                threading.excepthook = previous_threading_excepthook
                if previous_unraisablehook is not None:
                    sys.unraisablehook = previous_unraisablehook
                logging.captureWarnings(False)


def _run_tui_app(
    runner: Callable[[], Any],
    *,
    log_level: str = "INFO",
    log_file: Path | None = None,
) -> int:
    with _tui_runtime_logging(level=log_level, log_file=log_file):
        runner()
    return 0


def _run_launcher_with_logging(
    *,
    log_level: str = "INFO",
    log_file: Path | None = None,
) -> int:
    with _tui_runtime_logging(level=log_level, log_file=log_file):
        return _run_launcher()


def _run_root_tui() -> None:
    from src.tui.app import RootTuiApp

    return RootTuiApp().run()


def _run_benchmark_tui() -> None:
    from src.tui.benchmark.screen import BenchmarkApp

    BenchmarkApp().run()


def _run_report_tui() -> None:
    from src.tui.report.screen import ReportApp

    ReportApp().run()


def _run_config_tui() -> None:
    from src.tui.config.screen import SDKConfiguration

    SDKConfiguration().run()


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


def _benchmark_batch_dir(
    out_root: Path,
    *,
    task_id: str,
    verification_method: str,
    model: str,
    reasoning_effort: str | None = None,
    disambiguate_reasoning: bool = False,
) -> Path:
    """Return the batch directory for one task/method/model combination."""
    model_slug = _sanitize_model_slug(model)
    if disambiguate_reasoning and reasoning_effort:
        model_slug = f"{model_slug}__{_sanitize_model_slug(reasoning_effort)}"
    return out_root / verification_method / task_id / model_slug


def _log_benchmark_name_error(name: str) -> bool:
    error = benchmark_name_validation_error(name)
    if not error:
        return False
    logger.error("%s", error)
    return True


async def _benchmark_run_async(args: argparse.Namespace) -> int:
    try:
        from dotenv import load_dotenv

        load_dotenv(_REPO_ROOT / ".env")
    except ImportError:
        pass

    loader = PredefinedTaskLoader()
    try:
        task = loader.resolve(args.task.strip())
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 1

    if args.repeat < 1:
        logger.error("--repeat must be >= 1")
        return 1
    if args.max_retries < 0:
        logger.error("--max-retries must be >= 0")
        return 1

    effective_method = args.verification_method or task.verification_method
    pretty_mode = args.repeat > 1 and sys.stdout.isatty()

    out_root = (args.output or (_REPO_ROOT / "benchmarks")).resolve()
    pipeline_mode = pipeline_mode_for_predefined(task, effective_method)

    # --override-directory bypasses the normal batch-dir / run-numbering flow
    override_dir: Path | None = None
    if args.override_directory is not None:
        override_dir = args.override_directory.resolve()
        if args.repeat > 1:
            logger.warning(
                "--repeat is ignored when --override-directory is set; running once"
            )
            args.repeat = 1


    profile_id = args.profile or SettingsManager.DEFAULT_MODEL_PROFILE_ID
    profile = SettingsManager.resolve_profile_model_config(profile_id)
    if profile is None:
        logger.error("Model profile with ID '%s' not found in settings.", profile_id)
        return 1

    controller = BenchmarkController(
        callback=lambda msg: logger.debug("%s", msg),
    )

    model = profile.main_model.model_name
    reasoning = profile.main_model.reasoning_effort
    model_labels = [model]

    exit_code = 0

    if args.verification_method is not None:
        logger.info(
            "Overriding task verification method for %s: %s -> %s",
            task.task_id,
            task.verification_method,
            effective_method,
        )

    benchmark_started_monotonic = time.monotonic()
    logger.info(
        "Using profile %s model %s reasoning %s",
        profile_id,
        model,
        reasoning if reasoning else "<none>",
    )

    if override_dir is not None:
        # --override-directory: use the given directory as the workspace directly
        logger.info("Using override directory: %s", override_dir)
        batch_dir = override_dir.parent
        run_dirs: list[Path] = []
        next_run_index = 1  # not used meaningfully; we skip run numbering
        run_names = [override_dir.name]
        repeat = 1
    else:
        batch_dir = _benchmark_batch_dir(
            out_root,
            task_id=task.task_id,
            verification_method=effective_method,
            model=model,
            reasoning_effort=reasoning,
            disambiguate_reasoning=False,
        )
        run_dirs = []
        next_run_index = _next_run_index(batch_dir)
        run_names = [f"run_{next_run_index + i:03d}" for i in range(args.repeat)]
        repeat = args.repeat

    for i in range(repeat):
        run_name = run_names[i]
        if _log_benchmark_name_error(run_name):
            return 1
        if not pretty_mode:
            logger.info(
                "[%s | %s] %s start (%d/%d)",
                task.task_id,
                model,
                run_name,
                i + 1,
                repeat,
            )


        t0 = time.monotonic()
        pipeline_step_holder = [1]

        def _on_pipeline_step(step_index: int) -> None:
            pipeline_step_holder[0] = step_index

        def _on_visible(text: str) -> None:
            if text and not pretty_mode:
                logger.info("%s", text)

        bridge = HeadlessBenchmarkBridge(
            on_pipeline_step=_on_pipeline_step,
            on_visible=_on_visible,
            show_stream_deltas=False,
        )


        ws_mgr = BenchmarkWorkspace(base_dir=batch_dir)
        if override_dir is not None:
            # Use create() so the full workspace layout (Cargo.toml, src/, config.yaml, etc.) is set up
            ws_mgr = BenchmarkWorkspace(base_dir=override_dir.parent)
            try:
                ws = ws_mgr.create(
                    override_dir.name,
                    input_type=task.input_type,
                    verification_method=effective_method,
                )
            except (ValueError, FileExistsError) as exc:
                logger.error("%s", exc)
                return 1
        else:
            try:
                ws = ws_mgr.create(
                    run_name,
                    input_type=task.input_type,
                    verification_method=effective_method,
                )
            except (ValueError, FileExistsError) as exc:
                logger.error("%s", exc)
                return 1

        turn_type = BenchmarkTurnType.SEQUENTIAL if args.sequential else BenchmarkTurnType.CONTINUOUS

        try:
            benchmark_configuration = BenchmarkConfigurationFactory.build_configuration(
                profile_id=profile_id,
                benchmark_name=run_name,
                pipeline_mode=pipeline_mode,
                verification_method=effective_method,
                workspace_root=batch_dir,
                turn_type=turn_type,
                task_id=task.task_id,
                input_type=task.input_type,
                prepared_workspace=ws,
                stream_bridge = bridge,
                max_retries=args.max_retries,
            )
        except ValueError as exc:
            logger.error("%s", exc)
            return 1

        view = await controller.start_with_configuration(benchmark_configuration)
        run_label = f"[{run_name}]"
        if pretty_mode:
            pretty_title = task.name.strip() if task.name else task.task_id
            meta = format_pretty_meta_line(
                pipeline_mode, model_labels, task.task_id, repeat
            )
            outcome = await run_with_braille_spinner(
                view.wait(),
                title=pretty_title,
                meta_line=meta,
                model=model,
                run_index=i + 1,
                repeat_total=repeat,
                run_label=run_label,
                get_stage=lambda: pipeline_step_holder[0],
                benchmark_started_monotonic=benchmark_started_monotonic,
                run_started_monotonic=t0,
                log_path=ws / "benchmark.log",
            )
        else:
            outcome = await view.wait()
        run_elapsed_seconds = time.monotonic() - t0
        run_dirs.append(ws)

        metrics_data = _load_run_metrics(ws)
        summary_line = _format_run_summary(
            ws,
            elapsed_seconds=run_elapsed_seconds,
            session_error=outcome.session_error if outcome else None,
        )
        if pretty_mode:
            session_error = outcome.session_error if outcome else None
            passed = run_passed(metrics_data, session_error)
            rl = format_reasoning_label(reasoning)
            if passed:
                print(f"✓ Ran `{model}` : `{rl}` ({i + 1}/{repeat}) {run_label}")
            else:
                print(f"✗ Failed `{model}` : `{rl}` ({i + 1}/{repeat}) {run_label}")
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
                repeat,
                summary_line,
            )
        if outcome and outcome.session_error:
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

    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.config_tui:
        return _run_tui_app(
            _run_config_tui,
            log_level=args.log_level,
            log_file=args.log_file,
        )

    if args.benchmark_tui:
        return _run_tui_app(
            _run_benchmark_tui,
            log_level=args.log_level,
            log_file=args.log_file,
        )

    if args.report_tui:
        return _run_tui_app(
            _run_report_tui,
            log_level=args.log_level,
            log_file=args.log_file,
        )

    if args.command is None:
        return _run_launcher_with_logging(
            log_level=args.log_level,
            log_file=args.log_file,
        )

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

    return _run_launcher_with_logging(
        log_level=args.log_level,
        log_file=args.log_file,
    )


if __name__ == "__main__":
    raise SystemExit(main())
