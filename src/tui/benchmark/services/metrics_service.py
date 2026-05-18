"""Metrics persistence for benchmark TUI runs."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from src.benchmark.benchmark import (
    BenchmarkMetricsCollector,
    LlvmCoverageMetrics,
    build_metrics_payload,
    collect_llvm_cov_metrics,
)
from src.benchmark.workspace import BenchmarkWorkspace


async def persist_benchmark_result(
    *,
    workspace: Path,
    pipeline_state: Any | None,
    workspace_manager: BenchmarkWorkspace,
    bench_log: Callable[[str], None],
    model_id: str,
    running_started_at: float | None,
    metrics_collector: BenchmarkMetricsCollector | None,
    last_turn_elapsed_seconds: float,
    input_tokens_run: int,
    output_tokens_run: int,
    response_length: int,
    reasoning_effort: str | None = None,
    pipeline_summary: Any | None = None,
    save_pipeline_log_state: Any | None = None,
    skip_coverage_reason: str | None = None,
    coverage_timeout_seconds: float | None = None,
) -> None:
    """Persist metrics and pipeline state for a benchmark workspace."""

    bench_log("[session] Persisting metrics (llvm-cov may run) and pipeline_stages.json …")
    config = BenchmarkWorkspace.load_config(workspace)
    collector = metrics_collector or BenchmarkMetricsCollector()
    coverage_started = time.monotonic()

    def _coverage_line(message: str) -> None:
        bench_log(message.rstrip("\n"))

    if skip_coverage_reason is not None:
        bench_log(f"[session] collect_llvm_cov_metrics skipped: {skip_coverage_reason}")
        coverage_info = LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=skip_coverage_reason,
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )
    else:
        timeout_label = (
            f", timeout={coverage_timeout_seconds:g}s"
            if coverage_timeout_seconds is not None
            else ""
        )
        bench_log(f"[session] collect_llvm_cov_metrics starting{timeout_label} …")
        coverage_info = await collect_llvm_cov_metrics(
            workspace,
            timeout_seconds=coverage_timeout_seconds,
            log_line=_coverage_line,
        )
        coverage_elapsed = time.monotonic() - coverage_started
        bench_log(f"[session] collect_llvm_cov_metrics finished in {coverage_elapsed:.1f}s …")
        collector.add_coverage_time(coverage_elapsed)

    elapsed_total: float | None = None
    if running_started_at is not None:
        elapsed_total = time.monotonic() - running_started_at

    summary_payload = (
        pipeline_summary
        if pipeline_summary is not None
        else (pipeline_state.summary() if pipeline_state is not None else {})
    )

    payload = build_metrics_payload(
        workspace=workspace,
        benchmark_name=config.name,
        input_type=config.input_type,
        model=model_id or "gpt-4.1",
        reasoning_effort=reasoning_effort,
        task_definition_id=config.task_id,
        pipeline_summary=summary_payload,
        collector=collector,
        elapsed_seconds_total=elapsed_total,
        elapsed_seconds_llm_turn=float(last_turn_elapsed_seconds),
        input_tokens_run=input_tokens_run,
        output_tokens_run=output_tokens_run,
        response_length=response_length,
        coverage_info=coverage_info,
    )
    if config.save_metrics:
        workspace_manager.save_result(workspace, payload)
    pipeline_log_state = (
        save_pipeline_log_state if save_pipeline_log_state is not None else pipeline_state
    )
    if pipeline_log_state is not None:
        workspace_manager.save_pipeline_log(workspace, pipeline_log_state)
    bench_log("[session] Metrics and pipeline log write completed.")
