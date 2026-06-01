from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.benchmark.benchmark import LlvmCoverageMetrics
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import Pipeline, PipelineRecordOutcome
from src.benchmark.scoring import data as scoring_data
from src.benchmark.scoring.data import (
    CommonBenchmarkDataCalculator,
    _find_last_record_for_tool,
    _parse_test_result,
    _sum_durations_for_tool,
)


# ---------------------------------------------------------------------------
# Autouse fixture: mock cargo llvm-cov so the calculator constructor
# doesn't shell out to a real subprocess.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _mock_collect_llvm_cov(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake(*_args: Any, **_kwargs: Any) -> LlvmCoverageMetrics:
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=None,
            coverage=0.85,
            coverage_line_pct=0.85,
            coverage_region_pct=0.80,
        )

    monkeypatch.setattr(scoring_data, "collect_llvm_cov_metrics", _fake)

# ---------------------------------------------------------------------------
# Fake pipeline state for tests that don't need a real workspace
# ---------------------------------------------------------------------------


class FakePipelineState(Pipeline):
    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    def get_workspace(self) -> Path:
        return self._workspace


# ---------------------------------------------------------------------------
# Helper to build PipelineRecordOutcome instances quickly
# ---------------------------------------------------------------------------


def _record(
    tool_name: str,
    exit_code: int = 0,
    stage: str = "test_stage",
    duration_seconds: float = 1.0,
    timestamp_milliseconds: int = 1000,
) -> PipelineRecordOutcome:
    return PipelineRecordOutcome(
        stage=stage,
        tool_name=tool_name,
        exit_code=exit_code,
        goal="",
        advanced=False,
        next_stage=stage,
        reason="",
        duration_seconds=duration_seconds,
        timestamp_milliseconds=timestamp_milliseconds,
    )


# ---------------------------------------------------------------------------
# Helper: create a minimal benchmark folder so the calculator can load
# metrics/outcome.json and config.yaml from it.
# ---------------------------------------------------------------------------


def _make_benchmark_root(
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
) -> Path:
    """Create a minimal benchmark folder under *tmp_path* and return its root.

    Writes ``metrics/outcome.json`` and ``config.yaml`` so that
    ``CommonBenchmarkDataCalculator(benchmark_root)`` can load everything.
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

    # Write a minimal config.yaml so BenchmarkWorkspace.load_config works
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
        "Provider: test-provider\n"
        "Model: test-model\n"
        "Reasoning effort: None\n",
        encoding="utf-8",
    )

    return root


# ---------------------------------------------------------------------------
# Tests for module-level helpers
# ---------------------------------------------------------------------------


class TestParseTestResult:
    def test_ok_result(self) -> None:
        stdout = "test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out"
        passed, total = _parse_test_result(stdout)
        assert passed == 8
        assert total == 8

    def test_failed_result(self) -> None:
        stdout = "test result: FAILED. 7 passed; 2 failed; 1 ignored; 0 measured; 0 filtered out"
        passed, total = _parse_test_result(stdout)
        assert passed == 7
        assert total == 10

    def test_no_result_line(self) -> None:
        passed, total = _parse_test_result("some other output")
        assert passed == 0
        assert total == 0

    def test_empty_string(self) -> None:
        passed, total = _parse_test_result("")
        assert passed == 0
        assert total == 0

    def test_multiple_test_binaries_takes_last(self) -> None:
        stdout = (
            "running 9 tests\n"
            "test result: FAILED. 7 passed; 2 failed; 0 ignored\n"
            "\n"
            "running 5 tests\n"
            "test result: ok. 5 passed; 0 failed; 0 ignored\n"
        )
        passed, total = _parse_test_result(stdout)
        assert passed == 5
        assert total == 5


class TestSumDurationsForTool:
    def test_sums_matching_tool(self) -> None:
        records = [
            _record("read_file", duration_seconds=1.0),
            _record("cargo_build", duration_seconds=2.0),
            _record("read_file", duration_seconds=3.0),
        ]
        assert _sum_durations_for_tool(records, "read_file") == 4.0

    def test_no_matches_returns_zero(self) -> None:
        records = [_record("cargo_build", duration_seconds=2.0)]
        assert _sum_durations_for_tool(records, "read_file") == 0.0

    def test_empty_list(self) -> None:
        assert _sum_durations_for_tool([], "read_file") == 0.0


class TestFindLastRecordForTool:
    def test_finds_last_match(self) -> None:
        records = [
            _record("cargo_test", exit_code=101, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=2000),
        ]
        last = _find_last_record_for_tool(records, "cargo_test")
        assert last is not None
        assert last.exit_code == 0

    def test_no_match_returns_none(self) -> None:
        records = [_record("cargo_build")]
        assert _find_last_record_for_tool(records, "cargo_test") is None

    def test_empty_list(self) -> None:
        assert _find_last_record_for_tool([], "cargo_test") is None


# ---------------------------------------------------------------------------
# Tests for CommonBenchmarkDataCalculator
# ---------------------------------------------------------------------------


class TestLakeBuildAttempts:
    def test_counts_lake_build_records(self, tmp_path: Path) -> None:
        records = [
            _record("lake_build"),
            _record("cargo_build"),
            _record("lake_build"),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.lean_attempts == 2

    def test_zero_when_no_lake_build(self, tmp_path: Path) -> None:
        records = [_record("cargo_build"), _record("cargo_test")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.lean_attempts == 0


class TestLakeBuildSuccess:
    def test_true_when_any_lake_build_succeeds(self, tmp_path: Path) -> None:
        records = [
            _record("lake_build", exit_code=1),
            _record("lake_build", exit_code=0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.lean_build_success is True
        assert calc.lake_passed is True

    def test_false_when_all_lake_builds_fail(self, tmp_path: Path) -> None:
        records = [
            _record("lake_build", exit_code=1),
            _record("lake_build", exit_code=1),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.lean_build_success is False
        assert calc.lake_passed is False

    def test_false_when_no_lake_build(self, tmp_path: Path) -> None:
        records = [_record("cargo_build")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.lean_build_success is False


class TestLakeHasSorry:
    @pytest.mark.parametrize("scanner_result", [False, True])
    def test_scans_pipeline_workspace_proofs(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        scanner_result: bool,
    ) -> None:
        captured: dict[str, Path | str] = {}

        def fake_scan_extraction_for_sorry(workspace: Path, proofs_subdir: str) -> bool:
            captured["workspace"] = workspace
            captured["proofs_subdir"] = proofs_subdir
            return scanner_result

        monkeypatch.setattr(
            scoring_data,
            "scan_extraction_for_sorry",
            fake_scan_extraction_for_sorry,
        )
        root = _make_benchmark_root(tmp_path, records=[])
        calculator = CommonBenchmarkDataCalculator(root)

        assert calculator._calculate_lake_has_sorry() is scanner_result
        assert captured == {
            "workspace": root,
            "proofs_subdir": "proofs",
        }


class TestTestsPassedOnce:
    def test_true_when_any_cargo_test_passes(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=101),
            _record("cargo_test", exit_code=0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_passed_once is True

    def test_false_when_all_cargo_tests_fail(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=101),
            _record("cargo_test", exit_code=101),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_passed_once is False


class TestTestsPresentOnce:
    def test_true_when_cargo_test_exists(self, tmp_path: Path) -> None:
        records = [_record("cargo_test", exit_code=101)]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_present_once is True

    def test_false_when_no_cargo_test(self, tmp_path: Path) -> None:
        records = [_record("cargo_build")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_present_once is False


class TestTestsPassed:
    def test_true_when_last_cargo_test_passes(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=101, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=2000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_passed is True

    def test_false_when_last_cargo_test_fails(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=0, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=101, timestamp_milliseconds=2000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_passed is False

    def test_false_when_no_cargo_test(self, tmp_path: Path) -> None:
        records = [_record("cargo_build")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_passed is False


class TestUnitTestCounts:
    def test_returns_zero_when_no_stdout_available(self, tmp_path: Path) -> None:
        """PipelineRecordOutcome doesn't carry stdout, so counts default to 0."""
        records = [
            _record("cargo_test", exit_code=0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.unit_pass == 0
        assert calc.unit_total == 0

    def test_zero_when_no_successful_cargo_test(self, tmp_path: Path) -> None:
        records = [_record("cargo_test", exit_code=101)]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.unit_pass == 0
        assert calc.unit_total == 0


class TestPropTestCounts:
    def test_returns_zero_when_no_stdout_available(self, tmp_path: Path) -> None:
        """PipelineRecordOutcome doesn't carry stdout, so counts default to 0."""
        records = [
            _record("cargo_test", exit_code=0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.prop_pass == 0
        assert calc.prop_total == 0


class TestRecoveredTestCounts:
    def test_reads_latest_unit_and_prop_counts_from_benchmark_log(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=101, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=2000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        (root / "benchmark.log").write_text(
            "\n".join(
                [
                    "     Running tests/test_unit.rs (target/debug/deps/test_unit-old)",
                    "test result: FAILED. 3 passed; 3 failed; 0 ignored; 0 measured; 0 filtered out",
                    "     Running tests/test_prop.rs (target/debug/deps/test_prop-old)",
                    "test result: FAILED. 1 passed; 2 failed; 0 ignored; 0 measured; 0 filtered out",
                    "     Running tests/test_unit.rs (target/debug/deps/test_unit-new)",
                    "test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
                    "     Running tests/test_prop.rs (target/debug/deps/test_prop-new)",
                    "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
                ]
            ),
            encoding="utf-8",
        )

        calc = CommonBenchmarkDataCalculator(root)

        assert calc.unit_pass == 9
        assert calc.unit_total == 9
        assert calc.prop_pass == 4
        assert calc.prop_total == 4


class TestSubagentFlags:
    def test_test_subagent_ran_detects_generate(self, tmp_path: Path) -> None:
        records = [_record("subagent_generate_rust_tests")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_subagent_ran is True

    def test_unit_test_subagent_ran_detects_write(self, tmp_path: Path) -> None:
        records = [_record("subagent_write_rust_tests")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.unit_tests_subagent_ran is True

    def test_prop_test_subagent_ran_detects_write_prop(self, tmp_path: Path) -> None:
        records = [_record("subagent_write_rust_property_tests")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.prop_tests_subagent_ran is True

    def test_all_false_when_no_subagents(self, tmp_path: Path) -> None:
        records = [_record("cargo_build")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.tests_subagent_ran is False
        assert calc.unit_tests_subagent_ran is False
        assert calc.prop_tests_subagent_ran is False


class TestBuildPassed:
    def test_true_when_cargo_build_succeeds(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=101),
            _record("cargo_build", exit_code=0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.build_passed is True

    def test_false_when_no_cargo_build(self, tmp_path: Path) -> None:
        records = [_record("cargo_test")]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.build_passed is False


class TestTimingMetrics:
    def test_elapsed_seconds_total_from_timestamps(self, tmp_path: Path) -> None:
        records = [
            _record("read_file", timestamp_milliseconds=1000),
            _record("cargo_build", timestamp_milliseconds=5000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_total == 4.0

    def test_elapsed_seconds_total_empty(self, tmp_path: Path) -> None:
        root = _make_benchmark_root(tmp_path, records=[])
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_total == 0.0

    def test_elapsed_seconds_read_sums_read_file(self, tmp_path: Path) -> None:
        records = [
            _record("read_file", duration_seconds=0.5),
            _record("read_file", duration_seconds=0.3),
            _record("cargo_build", duration_seconds=2.0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_read == 0.8

    def test_elapsed_seconds_test_sums_cargo_test(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", duration_seconds=3.0),
            _record("cargo_test", duration_seconds=2.0),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_test == 5.0

    def test_elapsed_seconds_verification_sums_lake_build(self, tmp_path: Path) -> None:
        records = [
            _record("lake_build", duration_seconds=7.5),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_verification == 7.5

    def test_elapsed_seconds_coverage_sums_cargo_llvm_cov(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_llvm_cov", duration_seconds=0.66),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.elapsed_seconds_coverage == 0.66


class TestTokenMetrics:
    def test_token_totals(self, tmp_path: Path) -> None:
        root = _make_benchmark_root(
            tmp_path, records=[], input_tokens=100, output_tokens=50
        )
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.input_tokens == 100
        assert calc.output_tokens == 50
        assert calc.tokens_total == 150

    def test_response_length(self, tmp_path: Path) -> None:
        root = _make_benchmark_root(
            tmp_path, records=[], response_text="Hello, world!"
        )
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.response_length == 13

    def test_response_length_null(self, tmp_path: Path) -> None:
        root = _make_benchmark_root(
            tmp_path, records=[], response_text=None
        )
        calc = CommonBenchmarkDataCalculator(root)
        assert calc.response_length == 0


class TestToPayload:
    def test_payload_contains_all_calculated_fields(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, duration_seconds=0.1, timestamp_milliseconds=1000),
            _record(
                "cargo_test",
                exit_code=0,
                duration_seconds=3.0,
                timestamp_milliseconds=5000,
            ),
            _record("lake_build", exit_code=0, duration_seconds=7.5, timestamp_milliseconds=10000),
        ]
        root = _make_benchmark_root(
            tmp_path,
            records=records,
            input_tokens=1000,
            output_tokens=200,
            llm_turn_elapsed=50.0,
            response_text="response",
        )
        calc = CommonBenchmarkDataCalculator(root)
        payload = calc.to_payload()

        assert payload.input_tokens == 1000
        assert payload.output_tokens == 200
        assert payload.tokens_total == 1200
        assert payload.response_length == 8
        assert payload.elapsed_seconds_total == 9.0
        assert payload.elapsed_seconds_llm_turn == 50.0
        assert payload.elapsed_seconds_test == 3.0
        assert payload.elapsed_seconds_verification == 7.5
        assert payload.lean_attempts == 1
        assert payload.lean_build_success is True
        assert payload.lake_passed is True
        assert payload.build_passed is True
        assert payload.tests_passed is True
        assert payload.tests_passed_once is True
        assert payload.tests_present_once is True
        # unit/prop counts are 0 because PipelineRecordOutcome has no stdout
        assert payload.unit_pass == 0
        assert payload.unit_total == 0
        assert payload.prop_pass == 0
        assert payload.prop_total == 0


# ---------------------------------------------------------------------------
# Integration test: load from the test158 fixture
# ---------------------------------------------------------------------------


class TestLoadFromTest158Fixture:
    @pytest.fixture(scope="class")
    def fixture_path(self) -> Path:
        return Path(__file__).resolve().parent / "fixtures" / "test158"

    def test_loads_outcome_from_json(self, fixture_path: Path) -> None:
        outcome_path = fixture_path / "metrics" / "outcome.json"
        assert outcome_path.is_file(), f"Fixture not found: {outcome_path}"

        outcome = BenchmarkSessionOutcome.load_from_json(outcome_path)
        assert outcome is not None
        assert len(outcome.pipeline_record) > 0
        assert outcome.input_tokens == 1838523
        assert outcome.output_tokens == 17957

    def test_calculator_from_fixture(self, fixture_path: Path) -> None:
        # The fixture already has metrics/outcome.json and config.yaml,
        # so the calculator can load directly from the fixture root.
        calc = CommonBenchmarkDataCalculator(fixture_path)

        # Token metrics
        assert calc.input_tokens == 1838523
        assert calc.output_tokens == 17957
        assert calc.tokens_total == 1838523 + 17957

        # Lean metrics
        assert calc.lean_attempts == 1
        assert calc.lean_build_success is True
        assert calc.lake_passed is True

        # Build
        assert calc.build_passed is True

        # Tests - the last cargo_test in the fixture has exit_code 0
        assert calc.tests_passed is True
        assert calc.tests_passed_once is True
        assert calc.tests_present_once is True

        # Subagents
        assert calc.tests_subagent_ran is True

        # Timing
        assert calc.elapsed_seconds_total > 0
        assert calc.elapsed_seconds_llm_turn > 0

    def test_payload_from_fixture(self, fixture_path: Path) -> None:
        calc = CommonBenchmarkDataCalculator(fixture_path)

        payload = calc.to_payload()
        assert payload.input_tokens == 1838523
        assert payload.output_tokens == 17957
        assert payload.lean_attempts == 1
        assert payload.lean_build_success is True
        assert payload.lake_passed is True
        assert payload.build_passed is True
        assert payload.tests_passed is True
        assert payload.tests_passed_once is True
        assert payload.tests_present_once is True
        assert payload.tests_subagent_ran is True
        assert payload.elapsed_seconds_total > 0
