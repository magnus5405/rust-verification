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
from typing import TYPE_CHECKING, Any, Callable, Iterator, TextIO

from src.models.config import load_config
from src.models.model_manager import ModelManager
from src.tui.models import ResolvedProviderConfig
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
    configuration_for_profile,
    resolve_profile_model_config,
)
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.benchmark.orchestration.benchmark_session import HeadlessBenchmarkBridge
from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_predefined,
)
from src.benchmark.workspace import BENCHMARKS_ROOT, BenchmarkWorkspace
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


def _lean_build_success(metrics: dict[str, Any]) -> bool:
    lean = metrics.get("lean")
    if not isinstance(lean, dict):
        return False
    return bool(
        lean.get("lean_build_success")
        or lean.get("lean_build_success_achieved")
        or lean.get("lean_valid")
    )


def _retry_prompt_after_failed_lean(
    _workspace: Path,
    *,
    attempt: int,
    max_attempts: int = _MAX_AGENT_TURNS_PER_RUN,
) -> str:
    return (
        f"Lean verification has not succeeded yet. This is manual follow-up "
        f"{attempt}/{max_attempts}. Inspect the current workspace, fix the remaining "
        "Lean or translation issues, rerun the relevant build/check commands, and summarize what changed."
    )


def _logging_exc_info(
    exc_type: type[BaseException] | None,
    exc_value: BaseException | None,
    exc_traceback: TracebackType | None,
) -> _LoggingExcInfo:
    """Normalize exception triples to a shape accepted by ``logging`` typing."""
    if exc_type is None or exc_value is None:
        return (None, None, None)
    return (exc_type, exc_value, exc_traceback)


def _load_selected_sdk_runtime() -> tuple[str, str | None]:
    try:
        data = load_config()
        sdk_id = data.get("selected_sdk")
        selected_sdk = str(sdk_id) if isinstance(sdk_id, str) and sdk_id else "copilot"
        reasoning: str | None = None

        raw_sdks = data.get("sdks")
        if isinstance(raw_sdks, dict):
            sdk_payload = raw_sdks.get(selected_sdk)
            if isinstance(sdk_payload, dict):
                raw_reasoning = sdk_payload.get("reasoning_effort")
                if raw_reasoning:
                    reasoning = str(raw_reasoning)

        if reasoning is None:
            fallback_reasoning = (
                data.get(f"{selected_sdk}_reasoning_effort")
                or data.get("copilot_reasoning_effort")
                or data.get("reasoning_effort")
            )
            reasoning = str(fallback_reasoning) if fallback_reasoning else None
        return selected_sdk, reasoning
    except Exception:
        return "copilot", None


def _provider_config_from_flat_config(
    data: dict[str, Any],
    provider_id: str,
) -> ResolvedProviderConfig:
    providers = data.get("providers")
    payload = providers.get(provider_id) if isinstance(providers, dict) else None
    provider_payload = payload if isinstance(payload, dict) else {}
    provider_type = str(provider_payload.get("type", provider_id) or provider_id)
    if provider_id == "default" and provider_type == "default":
        provider_type = "copilot"
    is_hosted_copilot = provider_type == "copilot"
    fallback_model = data.get(f"{provider_id}_model") or (
        data.get("copilot_model") if is_hosted_copilot else ""
    )
    fallback_reasoning = data.get(f"{provider_id}_reasoning_effort") or (
        data.get("copilot_reasoning_effort") if is_hosted_copilot else ""
    )
    return ResolvedProviderConfig(
        provider_id=provider_id,
        type=provider_type,
        enabled=bool(provider_payload.get("enabled", False)),
        api_key=str(provider_payload.get("api_key", "") or ""),
        base_url=str(provider_payload.get("base_url", "") or ""),
        model=str(provider_payload.get("model", fallback_model) or ""),
        reasoning_effort=str(provider_payload.get("reasoning_effort", fallback_reasoning) or ""),
        wire_api=str(provider_payload.get("wire_api", "") or ""),
        bearer_token=str(provider_payload.get("bearer_token", "") or ""),
        extra=dict(provider_payload.get("extra", {}))
        if isinstance(provider_payload.get("extra"), dict)
        else {},
    )


def _load_selected_provider_runtime() -> tuple[str, ResolvedProviderConfig, str | None]:
    try:
        data = load_config()
        provider_raw = data.get("selected_provider") or data.get("selected_sdk")
        provider_id = str(provider_raw) if isinstance(provider_raw, str) and provider_raw else "default"
        provider = _provider_config_from_flat_config(data, provider_id)
        reasoning = provider.reasoning_effort or None
        if reasoning is None:
            _, reasoning = _load_selected_sdk_runtime()
        return provider_id, provider, reasoning
    except Exception:
        return "default", ResolvedProviderConfig(provider_id="default", type="copilot"), None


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


def _write_benchmark_log_text(log_file: TextIO, text: str, live_logger: logging.Logger | None) -> None:
    """Write benchmark log text and optionally mirror non-empty lines to live CLI output."""
    log_file.write(text)
    log_file.flush()
    if live_logger is None:
        return
    line = text.rstrip("\n")
    if line:
        live_logger.info("%s", line)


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

    effective_method = args.verification_method or task.verification_method
    pretty_mode = args.repeat > 1 and sys.stdout.isatty()

    out_root = (args.output or (_REPO_ROOT / "benchmarks")).resolve()
    pipeline_mode = pipeline_mode_for_predefined(task, effective_method)
    try:
        main_model, _subagent_model = resolve_profile_model_config(args.profile)
    except Exception as exc:
        logger.error("Failed to load profile configuration: %s", exc)
        return 1
    if not main_model.model_name:
        logger.error("Profile '%s' does not configure a model.", args.profile or "<selected>")
        return 1
    model = main_model.model_name
    reasoning = main_model.reasoning_effort
    model_labels = [model]

    exit_code = 0

    model_manager = ModelManager(lambda msg: logger.debug("%s", msg))
    available_clients = model_manager.get_available_clients()
    sdk_id = main_model.client_id
    if sdk_id not in available_clients:
        if "copilot" in available_clients:
            logger.warning(
                "Configured SDK '%s' is not available; defaulting to 'copilot'.",
                sdk_id,
            )
            sdk_id = "copilot"
        elif available_clients:
            fallback_client = available_clients[0]
            logger.warning(
                "Configured SDK '%s' is not available; defaulting to '%s'.",
                sdk_id,
                fallback_client,
            )
            sdk_id = fallback_client
        else:
            logger.error("No SDK backends are available.")
            return 1

    try:
        await model_manager.start_client(sdk_id)
    except EnvironmentError as exc:
        logger.error("%s", exc)
        return 1

    try:
        if pretty_mode:
            print()
            print(f"{sdk_id} SDK started and authenticated")
            print()
        elif args.verification_method is not None:
            logger.info(
                "Overriding task verification method for %s: %s -> %s",
                task.task_id,
                task.verification_method,
                effective_method,
            )

        benchmark_started_monotonic = time.monotonic()
        logger.info(
            "Using profile %s model %s reasoning %s",
            args.profile or "<selected>",
            model,
            reasoning if reasoning else "<none>",
        )

        batch_dir = _benchmark_batch_dir(
            out_root,
            task_id=task.task_id,
            verification_method=effective_method,
            model=model,
            reasoning_effort=reasoning,
            disambiguate_reasoning=False,
        )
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
            ws = ws_mgr.create(
                run_name,
                input_type=task.input_type,
                verification_method=effective_method,
            )
            PredefinedTaskLoader.materialize(
                ws,
                task,
                verification_method=effective_method,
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
            )
            controller = BenchmarkController(
                callback=lambda msg: logger.debug("%s", msg),
                model_manager=model_manager,
            )
            config = configuration_for_profile(
                profile_id=args.profile,
                benchmark_name=run_name,
                pipeline_mode=pipeline_mode,
                verification_method=effective_method,
                workspace_root=batch_dir,
                turn_type=BenchmarkTurnType.CONTINUOUS,
                task_id=task.task_id,
                input_type=task.input_type,
                prepared_workspace=ws,
                stream_bridge=bridge,
            )
            view = await controller.start_with_configuration(config)
            run_label = f"[{run_name}]"
            if pretty_mode:
                pretty_title = task.name.strip() if task.name else task.task_id
                meta = format_pretty_meta_line(
                    pipeline_mode, model_labels, task.task_id, args.repeat
                )
                outcome = await run_with_braille_spinner(
                    view.wait(),
                    title=pretty_title,
                    meta_line=meta,
                    model=model,
                    run_index=i + 1,
                    repeat_total=args.repeat,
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
                    print(f"✓ Ran `{model}` : `{rl}` ({i + 1}/{args.repeat}) {run_label}")
                else:
                    print(f"✗ Failed `{model}` : `{rl}` ({i + 1}/{args.repeat}) {run_label}")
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
    finally:
        await model_manager.stop_client(sdk_id)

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
