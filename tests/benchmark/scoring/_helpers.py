"""Shared helpers for benchmark scoring tests."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import PipelineRecordOutcome


def make_benchmark_root(
    tmp_path: Path,
    *,
    records: list[PipelineRecordOutcome] | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    llm_turn_elapsed: float = 0.0,
    response_text: str | None = None,
    session_error: str | None = None,
    input_type: str = "rust_code",
    verification_method: str | None = None,
    model_name: str = "test-model",
    provider_name: str = "test-provider",
) -> Path:
    """Create a minimal benchmark folder under *tmp_path* and return its root.

    Writes ``metrics/outcome.json``, ``config.yaml``, and ``benchmark.log`` so
    that ``CommonBenchmarkDataCalculator(benchmark_root)`` can load everything.
    """
    root = tmp_path / "bench"
    root.mkdir(parents=True, exist_ok=True)
    metrics_dir = root / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    outcome = BenchmarkSessionOutcome(
        pipeline_record=records or [],
        response_text=response_text,
        session_error=session_error,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        llm_turn_elapsed_seconds=llm_turn_elapsed,
    )
    outcome.save_as_json(metrics_dir / "outcome.json")

    vm = verification_method or "aeneas"
    config_yaml = (
        f"name: test\n"
        f"input:\n"
        f"  type: {input_type}\n"
        f"  file: input.rs\n"
        f"generator:\n"
        f"  generate_tests: true\n"
        f"  generate_specs: true\n"
        f"  generate_proofs: true\n"
        f"  max_retries_per_step: 3\n"
        f"verifier:\n"
        f"  verification_method: {vm}\n"
        f"  backends: [lean]\n"
        f"  hax_timeout_seconds: 120\n"
        f"  lean_timeout_seconds: 600\n"
        f"reporting:\n"
        f"  save_logs: true\n"
        f"  save_metrics: true\n"
    )
    (root / "config.yaml").write_text(config_yaml, encoding="utf-8")

    # Write a minimal benchmark.log so CommonBenchmarkDataCalculator can parse it
    (root / "benchmark.log").write_text(
        f"Provider: {provider_name}\n"
        f"Model: {model_name}\n"
        f"Reasoning effort: None\n",
        encoding="utf-8",
    )

    return root
