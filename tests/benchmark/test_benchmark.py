"""Tests for benchmark metrics schema, parsing, and scoring."""

from __future__ import annotations

import asyncio
import math
from pathlib import Path

import pytest

from src.models.tools import _rust_tests_bypass_library_coverage

from src.benchmark.benchmark import (
    BenchmarkMetricsCollector,
    LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS,
    LlvmCoverageMetrics,
    build_metrics_payload,
    collect_llvm_cov_metrics,
    compute_quality,
    compute_score,
    compute_rates,
    parse_cargo_test_counts,
    scan_lean_for_sorry,
    SCORE_ALPHA,
    SCORE_BETA,
)


def test_rust_tests_bypass_library_coverage_detects_path_include() -> None:
    assert _rust_tests_bypass_library_coverage(
        '#[path = "../src/lib.rs"]\nmod lib_under_test;\n'
    )
    assert _rust_tests_bypass_library_coverage(
        'mod x { include!("../src/lib.rs"); }'
    )
    assert not _rust_tests_bypass_library_coverage(
        "use mycrate::*;\n#[test]\nfn t() { assert_eq!(f(), 1); }\n"
    )


def test_parse_cargo_test_counts_ok() -> None:
    out = """
running 3 tests
test foo ... ok
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
"""
    assert parse_cargo_test_counts(out) == (3, 3)


def test_parse_cargo_test_counts_failed() -> None:
    out = """
test result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out
"""
    assert parse_cargo_test_counts(out) == (2, 3)


def test_parse_cargo_test_counts_empty() -> None:
    assert parse_cargo_test_counts("") == (0, 0)


def test_compute_rates_zero_totals() -> None:
    assert compute_rates(0, 0, 0, 0) == (0.0, 0.0)


def test_compute_quality_and_score() -> None:
    q = compute_quality(
        lean_attempts=2,
        lean_valid=True,
        unit_rate=1.0,
        prop_rate=1.0,
        coverage=1.0,
    )
    assert q == pytest.approx(0.5 / 2 + 0.5 * 1.0)
    tokens = 1000
    seconds = 60.0
    s = compute_score(quality=q, tokens_total=tokens, elapsed_seconds_total=seconds)
    denom = 1.0 + SCORE_ALPHA * math.log1p(tokens) + SCORE_BETA * math.log1p(seconds)
    assert s == pytest.approx(q / denom)


def test_scan_lean_for_sorry(tmp_path: Path) -> None:
    lean = tmp_path / "lean"
    lean.mkdir()
    (lean / "ok.lean").write_text("theorem t : True := by trivial", encoding="utf-8")
    assert not scan_lean_for_sorry(lean)
    (lean / "bad.lean").write_text("theorem t : True := by sorry", encoding="utf-8")
    assert scan_lean_for_sorry(lean)


def test_build_metrics_payload_structure(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "config.yaml").write_text(
        "name: demo\ninput:\n  type: rust_code\n  file: input.rs\n"
        "generator: {generate_tests: true, generate_specs: true, generate_proofs: true, max_retries_per_step: 3}\n"
        "verifier: {backends: [lean], hax_timeout_seconds: 120, lean_timeout_seconds: 600}\n"
        "reporting: {save_logs: true, save_metrics: true}\n",
        encoding="utf-8",
    )
    col = BenchmarkMetricsCollector()
    col.lean_attempts = 1
    col.lean_build_success_achieved = True
    col.lean_build_last_success = True
    col.note_full_tests_passed(
        "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
        "test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
    )
    pl = {
        "build_passed": True,
        "tests_passed": True,
        "hax_passed": True,
        "lake_passed": True,
        "tests_subagent_ran": True,
        "unit_tests_subagent_ran": True,
        "prop_tests_subagent_ran": True,
        "hax_subagent_ran": True,
        "tests_present_once": True,
        "tests_passed_once": True,
        "hax_annotations_present_once": True,
        "stages": [],
    }
    payload = build_metrics_payload(
        workspace=ws,
        benchmark_name="demo",
        input_type="rust_code",
        model="test-model",
        reasoning_effort="xhigh",
        pipeline_summary=pl,
        collector=col,
        elapsed_seconds_total=10.0,
        elapsed_seconds_llm_turn=5.0,
        input_tokens_run=100,
        output_tokens_run=50,
        response_length=20,
        coverage_info=LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=None,
            coverage=0.8,
            coverage_line_pct=0.8,
            coverage_region_pct=0.75,
        ),
    )
    assert payload["meta"]["benchmark_name"] == "demo"
    assert payload["meta"]["reasoning_effort"] == "xhigh"
    assert payload["tokens"]["tokens_total"] == 150
    assert payload["tests"]["achievement"]["unit_pass"] == 2
    assert payload["lean"]["lean_valid"] is True
    assert "scoring" in payload
    assert payload["scoring"]["score_alpha"] == SCORE_ALPHA
    sc = payload["scoring"]
    q_parts = sc["quality_lean"] + sc["quality_unit"] + sc["quality_prop"]
    assert q_parts == pytest.approx(sc["quality"])
    assert sc["score"] == pytest.approx(sc["quality"] / sc["efficiency_denominator"])
    wall = payload["timing"]["elapsed_seconds_total"]
    tt = payload["tokens"]["tokens_total"]
    exp_denom = 1.0 + SCORE_ALPHA * math.log1p(tt) + SCORE_BETA * math.log1p(wall)
    assert sc["efficiency_denominator"] == pytest.approx(exp_denom)


def test_achievement_not_used_without_tests_passed_once(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "config.yaml").write_text(
        "name: x\ninput:\n  type: rust_code\n  file: input.rs\n"
        "generator: {generate_tests: true, generate_specs: true, generate_proofs: true, max_retries_per_step: 3}\n"
        "verifier: {backends: [lean], hax_timeout_seconds: 120, lean_timeout_seconds: 600}\n"
        "reporting: {save_logs: true, save_metrics: true}\n",
        encoding="utf-8",
    )
    col = BenchmarkMetricsCollector()
    col.note_full_tests_passed(
        "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
        "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
    )
    pl = {"tests_passed_once": False, "stages": []}
    payload = build_metrics_payload(
        workspace=ws,
        benchmark_name="x",
        input_type="rust_code",
        model="m",
        pipeline_summary=pl,
        collector=col,
        elapsed_seconds_total=1.0,
        elapsed_seconds_llm_turn=1.0,
        input_tokens_run=0,
        output_tokens_run=0,
        response_length=0,
        coverage_info=LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=None,
            coverage=1.0,
            coverage_line_pct=1.0,
            coverage_region_pct=None,
        ),
    )
    assert payload["scoring"]["quality"] == pytest.approx(0.0)
    assert payload["scoring"]["quality_lean"] == pytest.approx(0.0)
    assert payload["scoring"]["quality_unit"] == pytest.approx(0.0)
    assert payload["scoring"]["quality_prop"] == pytest.approx(0.0)
    assert "reasoning_effort" not in payload["meta"]


def test_compact_cargo_stderr_keeps_failure_tail() -> None:
    from src.benchmark.benchmark import _compact_cargo_stderr

    head = "\n".join(f"   Compiling crate{i} v1" for i in range(120))
    tail = "failures:\n  dot_product -- FAILED\n\ntest result: FAILED. 0 passed; 1 failed"
    blob = head + "\n\n" + tail
    out = _compact_cargo_stderr(blob, max_chars=500)
    assert "crate0" not in out
    assert "test result: FAILED" in out


def test_compact_cargo_stderr_truncates_very_long_tail() -> None:
    from src.benchmark.benchmark import _compact_cargo_stderr

    filler = "x" * 4000
    err = "preamble\nfailures:\n" + filler + "\nEND_MARKER"
    out = _compact_cargo_stderr(err, max_chars=200)
    assert "chars in full stderr" in out
    assert "END_MARKER" in out


@pytest.mark.asyncio
async def test_collect_llvm_cov_metrics_subprocess_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hung ``cargo llvm-cov`` must not block the benchmark forever."""

    class FakeProc:
        def __init__(self) -> None:
            self.returncode: int | None = None
            self.pid = 99999

        async def communicate(self) -> tuple[bytes, bytes]:
            await asyncio.sleep(3600.0)
            return b"", b""

        def kill(self) -> None:
            pass

        async def wait(self) -> int:
            self.returncode = -9
            return 0

    async def fake_exec(*_args: object, **_kwargs: object) -> FakeProc:
        return FakeProc()

    monkeypatch.setattr("src.benchmark.benchmark.os.killpg", lambda *_a, **_k: None)
    monkeypatch.setattr("src.benchmark.benchmark.os.getpgid", lambda _p: 99999)
    monkeypatch.setattr("src.benchmark.benchmark.asyncio.create_subprocess_exec", fake_exec)
    monkeypatch.setattr(
        "src.benchmark.benchmark.shutil.which",
        lambda name: "/fake/cargo" if name == "cargo" else None,
    )

    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "x"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    result = await collect_llvm_cov_metrics(tmp_path, timeout_seconds=0.05)
    assert result.coverage is None
    assert result.coverage_line_pct is None
    assert result.coverage_region_pct is None
    err = result.coverage_error or ""
    assert "timed out" in err
    assert "0.05" in err


def test_llvm_cov_default_timeout_constant_is_positive() -> None:
    assert LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS >= 120.0
