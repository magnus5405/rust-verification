from __future__ import annotations

from pathlib import Path

import pytest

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
    def test_counts_lake_build_records(self) -> None:
        records = [
            _record("lake_build"),
            _record("cargo_build"),
            _record("lake_build"),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.lean_attempts == 2

    def test_zero_when_no_lake_build(self) -> None:
        records = [_record("cargo_build"), _record("cargo_test")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.lean_attempts == 0


class TestLakeBuildSuccess:
    def test_true_when_any_lake_build_succeeds(self) -> None:
        records = [
            _record("lake_build", exit_code=1),
            _record("lake_build", exit_code=0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.lean_build_success is True
        assert calc.lake_passed is True

    def test_false_when_all_lake_builds_fail(self) -> None:
        records = [
            _record("lake_build", exit_code=1),
            _record("lake_build", exit_code=1),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.lean_build_success is False
        assert calc.lake_passed is False

    def test_false_when_no_lake_build(self) -> None:
        records = [_record("cargo_build")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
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
        calculator = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=FakePipelineState(tmp_path),
            )
        )

        assert calculator._calculate_lake_has_sorry() is scanner_result
        assert captured == {
            "workspace": tmp_path,
            "proofs_subdir": "proofs",
        }

    def test_returns_false_when_no_pipeline_state(self) -> None:
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=None,
            )
        )
        assert calc.lean_has_sorry is False


class TestTestsPassedOnce:
    def test_true_when_any_cargo_test_passes(self) -> None:
        records = [
            _record("cargo_test", exit_code=101),
            _record("cargo_test", exit_code=0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_passed_once is True

    def test_false_when_all_cargo_tests_fail(self) -> None:
        records = [
            _record("cargo_test", exit_code=101),
            _record("cargo_test", exit_code=101),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_passed_once is False


class TestTestsPresentOnce:
    def test_true_when_cargo_test_exists(self) -> None:
        records = [_record("cargo_test", exit_code=101)]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_present_once is True

    def test_false_when_no_cargo_test(self) -> None:
        records = [_record("cargo_build")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_present_once is False


class TestTestsPassed:
    def test_true_when_last_cargo_test_passes(self) -> None:
        records = [
            _record("cargo_test", exit_code=101, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=2000),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_passed is True

    def test_false_when_last_cargo_test_fails(self) -> None:
        records = [
            _record("cargo_test", exit_code=0, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=101, timestamp_milliseconds=2000),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_passed is False

    def test_false_when_no_cargo_test(self) -> None:
        records = [_record("cargo_build")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_passed is False


class TestUnitTestCounts:
    def test_returns_zero_when_no_stdout_available(self) -> None:
        """PipelineRecordOutcome doesn't carry stdout, so counts default to 0."""
        records = [
            _record("cargo_test", exit_code=0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.unit_pass == 0
        assert calc.unit_total == 0

    def test_zero_when_no_successful_cargo_test(self) -> None:
        records = [_record("cargo_test", exit_code=101)]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.unit_pass == 0
        assert calc.unit_total == 0


class TestPropTestCounts:
    def test_returns_zero_when_no_stdout_available(self) -> None:
        """PipelineRecordOutcome doesn't carry stdout, so counts default to 0."""
        records = [
            _record("cargo_test", exit_code=0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.prop_pass == 0
        assert calc.prop_total == 0


class TestSubagentFlags:
    def test_test_subagent_ran_detects_generate(self) -> None:
        records = [_record("subagent_generate_rust_tests")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_subagent_ran is True

    def test_unit_test_subagent_ran_detects_write(self) -> None:
        records = [_record("subagent_write_rust_tests")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.unit_tests_subagent_ran is True

    def test_prop_test_subagent_ran_detects_write_prop(self) -> None:
        records = [_record("subagent_write_rust_property_tests")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.prop_tests_subagent_ran is True

    def test_all_false_when_no_subagents(self) -> None:
        records = [_record("cargo_build")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.tests_subagent_ran is False
        assert calc.unit_tests_subagent_ran is False
        assert calc.prop_tests_subagent_ran is False


class TestBuildPassed:
    def test_true_when_cargo_build_succeeds(self) -> None:
        records = [
            _record("cargo_build", exit_code=101),
            _record("cargo_build", exit_code=0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.build_passed is True

    def test_false_when_no_cargo_build(self) -> None:
        records = [_record("cargo_test")]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.build_passed is False


class TestTimingMetrics:
    def test_elapsed_seconds_total_from_timestamps(self) -> None:
        records = [
            _record("read_file", timestamp_milliseconds=1000),
            _record("cargo_build", timestamp_milliseconds=5000),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_total == 4.0

    def test_elapsed_seconds_total_empty(self) -> None:
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_total == 0.0

    def test_elapsed_seconds_read_sums_read_file(self) -> None:
        records = [
            _record("read_file", duration_seconds=0.5),
            _record("read_file", duration_seconds=0.3),
            _record("cargo_build", duration_seconds=2.0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_read == 0.8

    def test_elapsed_seconds_test_sums_cargo_test(self) -> None:
        records = [
            _record("cargo_test", duration_seconds=3.0),
            _record("cargo_test", duration_seconds=2.0),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_test == 5.0

    def test_elapsed_seconds_verification_sums_lake_build(self) -> None:
        records = [
            _record("lake_build", duration_seconds=7.5),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_verification == 7.5

    def test_elapsed_seconds_coverage_sums_cargo_llvm_cov(self) -> None:
        records = [
            _record("cargo_llvm_cov", duration_seconds=0.66),
        ]
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
            )
        )
        assert calc.elapsed_seconds_coverage == 0.66


class TestTokenMetrics:
    def test_token_totals(self) -> None:
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=FakePipelineState(Path("/tmp")),
                input_tokens=100,
                output_tokens=50,
            )
        )
        assert calc.input_tokens == 100
        assert calc.output_tokens == 50
        assert calc.tokens_total == 150

    def test_response_length(self) -> None:
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=FakePipelineState(Path("/tmp")),
                response_text="Hello, world!",
            )
        )
        assert calc.response_length == 13

    def test_response_length_null(self) -> None:
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=[],
                pipeline_state=FakePipelineState(Path("/tmp")),
                response_text=None,
            )
        )
        assert calc.response_length == 0


class TestToPayload:
    def test_payload_contains_all_calculated_fields(self) -> None:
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
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=records,
                pipeline_state=FakePipelineState(Path("/tmp")),
                input_tokens=1000,
                output_tokens=200,
                llm_turn_elapsed_seconds=50.0,
                response_text="response",
            )
        )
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
        outcome_path = fixture_path / "metrics" / "outcome.json"
        outcome = BenchmarkSessionOutcome.load_from_json(outcome_path)

        # Use the fixture workspace as the pipeline state
        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=outcome.pipeline_record,
                pipeline_state=FakePipelineState(fixture_path),
                input_tokens=outcome.input_tokens,
                output_tokens=outcome.output_tokens,
                llm_turn_elapsed_seconds=outcome.llm_turn_elapsed_seconds,
                response_text=outcome.response_text,
            )
        )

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
        outcome_path = fixture_path / "metrics" / "outcome.json"
        outcome = BenchmarkSessionOutcome.load_from_json(outcome_path)

        calc = CommonBenchmarkDataCalculator(
            BenchmarkSessionOutcome(
                pipeline_record=outcome.pipeline_record,
                pipeline_state=FakePipelineState(fixture_path),
                input_tokens=outcome.input_tokens,
                output_tokens=outcome.output_tokens,
                llm_turn_elapsed_seconds=outcome.llm_turn_elapsed_seconds,
                response_text=outcome.response_text,
            )
        )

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
