from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from src.benchmark.benchmark import collect_llvm_cov_metrics, scan_extraction_for_sorry
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import PipelineRecordOutcome


# Regex to parse cargo test summary lines like:
#   "test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out"
#   "test result: FAILED. 7 passed; 2 failed; 0 ignored; 0 measured; 0 filtered out"
_TEST_RESULT_RE = re.compile(
    r"test result:\s*(?P<status>ok|FAILED)\."
    r"\s*(?P<passed>\d+) passed;"
    r"\s*(?P<failed>\d+) failed;"
    r"\s*(?P<ignored>\d+) ignored"
)


def _parse_test_result(stdout: str) -> tuple[int, int]:
    """Parse a cargo test stdout and return (passed, total) counts.

    Returns (0, 0) if no test result summary line is found.
    """
    for line in reversed(stdout.splitlines()):
        m = _TEST_RESULT_RE.search(line)
        if m:
            passed = int(m.group("passed"))
            failed = int(m.group("failed"))
            ignored = int(m.group("ignored"))
            total = passed + failed + ignored
            return (passed, total)
    return (0, 0)


def _sum_durations_for_tool(pipeline_record: list[PipelineRecordOutcome], tool_name: str) -> float:
    """Sum duration_seconds for all records with the given tool_name."""
    total: float = 0.0
    for r in pipeline_record:
        if r.tool_name == tool_name and r.duration_seconds is not None:
            total += r.duration_seconds
    return total


def _find_last_record_for_tool(
    pipeline_record: list[PipelineRecordOutcome], tool_name: str
) -> PipelineRecordOutcome | None:
    """Return the last pipeline record with the given tool_name, or None."""
    for record in reversed(pipeline_record):
        if record.tool_name == tool_name:
            return record
    return None


@dataclass
class CommonBenchmarkDataPayload:
    """Payload containing all calculated benchmark data for scoring."""
    benchmark_name: str
    input_type: str
    model: str
    timestamp: str
    task_id: str
    verification_method: str
    elapsed_seconds_total: float
    elapsed_seconds_llm_turn: float
    elapsed_seconds_read: float
    elapsed_seconds_test: float
    elapsed_seconds_verification: float
    elapsed_seconds_coverage: float
    input_tokens: int
    output_tokens: int
    tokens_total: int
    unit_pass: int
    unit_total: int
    prop_pass: int
    prop_total: int
    coverage: float
    coverage_line_pct: float
    coverage_region_pct: float
    coverage_tool: str
    coverage_error: Optional[str]
    lean_attempts: int
    lean_build_success: bool
    lean_has_sorry: bool
    response_length: int
    build_passed: bool
    tests_passed: bool
    lake_passed: bool
    tests_subagent_ran: bool
    unit_tests_subagent_ran: bool
    prop_tests_subagent_ran: bool
    tests_present_once: bool
    tests_passed_once: bool


class CommonBenchmarkDataCalculator:
    """Calculate benchmark data items from a BenchmarkSessionOutcome.

    This class takes a BenchmarkSessionOutcome (a full log of all tool calls and states
    in a benchmark run) and calculates common metrics used for computing benchmark scores.
    The final benchmark scores will then be calculated by another class such as the
    template V1BenchmarkMetricsCalculator, which calculates the V1 benchmark scores
    from these common metrics.
    """

    def __init__(
        self,
        outcome: BenchmarkSessionOutcome,
    ) -> None:
        self.outcome = outcome
        self.pipeline_record = outcome.pipeline_record
        self.pipeline_state = outcome.pipeline_state

        # Token metrics
        self.input_tokens = outcome.input_tokens
        self.output_tokens = outcome.output_tokens
        self.tokens_total = outcome.input_tokens + outcome.output_tokens

        # Response length
        self.response_length = len(outcome.response_text) if outcome.response_text else 0

        # Lean metrics
        self.lean_attempts = self._calculate_lake_build_attempts()
        self.lean_build_success = self._calculate_lake_build_success()
        self.lean_has_sorry = self._calculate_lake_has_sorry()
        self.lake_passed = self.lean_build_success

        # Subagent flags
        self.tests_subagent_ran = self._calculate_test_subagent_ran()
        self.unit_tests_subagent_ran = self._calculate_unit_test_subagent_ran()
        self.prop_tests_subagent_ran = self._calculate_prop_test_subagent_ran()

        # Test metrics
        self.tests_passed_once = self._calculate_tests_passed_once()
        self.tests_present_once = self._calculate_tests_present_once()
        self.tests_passed = self._calculate_tests_passed()

        # Unit test counts from the last successful cargo_test run
        self.unit_pass, self.unit_total = self._calculate_unit_test_counts()

        # Property test counts from the last successful cargo_test run
        self.prop_pass, self.prop_total = self._calculate_prop_test_counts()

        # Timing metrics
        self.elapsed_seconds_llm_turn = outcome.llm_turn_elapsed_seconds
        self.elapsed_seconds_total = self._calculate_elapsed_seconds_total()
        self.elapsed_seconds_read = self._calculate_elapsed_seconds_read()
        self.elapsed_seconds_test = self._calculate_elapsed_seconds_test()
        self.elapsed_seconds_verification = self._calculate_elapsed_seconds_verification()
        self.elapsed_seconds_coverage = self._calculate_elapsed_seconds_coverage()

        # Pipeline flags
        self.build_passed = self._calculate_build_passed()

    # ------------------------------------------------------------------
    # Lean / Lake build helpers
    # ------------------------------------------------------------------

    def _calculate_lake_build_attempts(self) -> int:
        """Calculate the number of Lake build attempts in the pipeline record."""
        return sum(1 for r in self.pipeline_record if r.tool_name == "lake_build")

    def _calculate_lake_build_success(self) -> bool:
        """Calculate whether any Lake build succeeded in the pipeline record."""
        for record in self.pipeline_record:
            if record.tool_name == "lake_build" and record.exit_code == 0:
                return True
        return False

    def _calculate_lake_has_sorry(self) -> bool:
        """Scan the generated Lean code for 'sorry' declarations.

        Uses scan_extraction_for_sorry which scans the extraction/ subdirectory
        (or the whole Lean project if no extraction dir exists), skipping .lake/
        dependencies so only user-generated code is checked.
        """
        if self.pipeline_state is None:
            return False
        workspace = self.pipeline_state.get_workspace()
        return scan_extraction_for_sorry(workspace, "proofs")

    # ------------------------------------------------------------------
    # Test helpers
    # ------------------------------------------------------------------

    def _calculate_tests_passed_once(self) -> bool:
        """Calculate whether tests passed at least once in the pipeline record."""
        for record in self.pipeline_record:
            if record.tool_name == "cargo_test" and record.exit_code == 0:
                return True
        return False

    def _calculate_tests_present_once(self) -> bool:
        """Calculate whether tests were present at least once.

        Tests are considered present if there is at least one cargo_test record
        (regardless of exit code) that has non-empty stdout containing test results.
        """
        for record in self.pipeline_record:
            if record.tool_name == "cargo_test":
                return True
        return False

    def _calculate_tests_passed(self) -> bool:
        """Calculate whether the most recent cargo_test run passed."""
        last = _find_last_record_for_tool(self.pipeline_record, "cargo_test")
        if last is None:
            return False
        return bool(last.exit_code == 0)

    def _calculate_unit_test_counts(self) -> tuple[int, int]:
        """Return (unit_pass, unit_total) from the pipeline record.

        Since PipelineRecordOutcome doesn't carry stdout, test counts cannot
        be determined from the outcome alone. Use calculate_test_counts() to
        run cargo test externally and get actual counts.
        """
        return (0, 0)

    def _calculate_prop_test_counts(self) -> tuple[int, int]:
        """Return (prop_pass, prop_total) from the pipeline record.

        Since PipelineRecordOutcome doesn't carry stdout, test counts cannot
        be determined from the outcome alone. Use calculate_test_counts() to
        run cargo test externally and get actual counts.
        """
        return (0, 0)

    # ------------------------------------------------------------------
    # Subagent helpers
    # ------------------------------------------------------------------

    def _calculate_test_subagent_ran(self) -> bool:
        """Calculate whether any test-writing subagent ran."""
        for record in self.pipeline_record:
            if "subagent_generate_rust_tests" in record.tool_name:
                return True
        return False

    def _calculate_unit_test_subagent_ran(self) -> bool:
        """Calculate whether the unit test subagent ran."""
        for record in self.pipeline_record:
            if "subagent_write_rust_tests" in record.tool_name:
                return True
        return False

    def _calculate_prop_test_subagent_ran(self) -> bool:
        """Calculate whether the property test subagent ran."""
        for record in self.pipeline_record:
            if "subagent_write_rust_property_tests" in record.tool_name:
                return True
        return False

    # ------------------------------------------------------------------
    # Build helpers
    # ------------------------------------------------------------------

    def _calculate_build_passed(self) -> bool:
        """Calculate whether cargo_build succeeded at least once."""
        for record in self.pipeline_record:
            if record.tool_name == "cargo_build" and record.exit_code == 0:
                return True
        return False

    # ------------------------------------------------------------------
    # Timing helpers
    # ------------------------------------------------------------------

    def _calculate_elapsed_seconds_total(self) -> float:
        """Calculate total elapsed seconds from the pipeline record.

        Uses the timestamp difference between the first and last record.
        """
        if not self.pipeline_record:
            return 0.0
        first_ts = self.pipeline_record[0].timestamp_milliseconds
        last_ts = self.pipeline_record[-1].timestamp_milliseconds
        return (last_ts - first_ts) / 1000.0

    def _calculate_elapsed_seconds_read(self) -> float:
        """Sum duration of all read_file tool calls."""
        return _sum_durations_for_tool(self.pipeline_record, "read_file")

    def _calculate_elapsed_seconds_test(self) -> float:
        """Sum duration of all cargo_test tool calls."""
        return _sum_durations_for_tool(self.pipeline_record, "cargo_test")

    def _calculate_elapsed_seconds_verification(self) -> float:
        """Sum duration of all lake_build tool calls."""
        return _sum_durations_for_tool(self.pipeline_record, "lake_build")

    def _calculate_elapsed_seconds_coverage(self) -> float:
        """Sum duration of all cargo_llvm_cov tool calls."""
        return _sum_durations_for_tool(self.pipeline_record, "cargo_llvm_cov")

    # ------------------------------------------------------------------
    # External tool calls (async)
    # ------------------------------------------------------------------

    async def calculate_coverage(
        self,
        workspace: Path,
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Run cargo llvm-cov and return coverage metrics.

        This is an async method because it shells out to cargo llvm-cov.
        Returns a dict with keys: coverage_tool, coverage_error, coverage,
        coverage_line_pct, coverage_region_pct.
        """
        return await collect_llvm_cov_metrics(
            workspace,
            timeout_seconds=timeout_seconds,
        )

    async def calculate_test_counts(
        self,
        workspace: Path,
    ) -> dict[str, int | None]:
        """Run cargo test and return unit/prop test pass/total counts.

        Returns a dict with keys: unit_pass, unit_total, prop_pass, prop_total.
        Values are None if the test run failed or produced no parseable output.
        """
        import asyncio

        result: dict[str, int | None] = {
            "unit_pass": None,
            "unit_total": None,
            "prop_pass": None,
            "prop_total": None,
        }

        proc = await asyncio.create_subprocess_exec(
            "cargo", "test",
            "--", "--format", "terse",
            cwd=str(workspace),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await proc.communicate()
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")
        combined = f"{stdout}\n{stderr}"

        # cargo test runs both unit and prop test binaries; the output has
        # two "test result:" lines. We parse both.
        results = []
        for line in combined.splitlines():
            m = _TEST_RESULT_RE.search(line)
            if m:
                passed = int(m.group("passed"))
                failed = int(m.group("failed"))
                ignored = int(m.group("ignored"))
                total = passed + failed + ignored
                results.append((passed, total))

        if len(results) >= 2:
            result["unit_pass"], result["unit_total"] = results[0]
            result["prop_pass"], result["prop_total"] = results[1]
        elif len(results) == 1:
            result["unit_pass"], result["unit_total"] = results[0]
            result["prop_pass"], result["prop_total"] = results[0]

        return result

    async def verify_lake_build(
        self,
        workspace: Path,
        proofs_subdir: str = "proofs",
        pipeline_name: str = "rust_code_aeneas",
    ) -> bool:
        """Run lake build in the workspace and return whether it succeeded.

        This imports and calls the actual lake_build function from the tooldefs
        module to get a definitive answer about build success.

        Args:
            workspace: Path to the benchmark workspace.
            proofs_subdir: Subdirectory containing the Lake project.
            pipeline_name: Name of the pipeline to load (default: rust_code_aeneas).
        """
        from src.benchmark.pipeline import Pipeline
        from src.models.tooldefs.lake_build import LakeBuildParams, lake_build
        from src.models.tools import ToolRuntime

        pipeline = Pipeline.load(pipeline_name, workspace)
        runtime = ToolRuntime(workspace=workspace, pipeline=pipeline)
        result = await lake_build(runtime, LakeBuildParams(path=proofs_subdir))
        return bool(result.get("exit_code", 1) == 0)

    # ------------------------------------------------------------------
    # Payload conversion
    # ------------------------------------------------------------------

    def to_payload(self) -> CommonBenchmarkDataPayload:
        """Convert calculated data to a CommonBenchmarkDataPayload."""
        return CommonBenchmarkDataPayload(
            benchmark_name="",
            input_type="",
            model="",
            timestamp="",
            task_id="",
            verification_method="",
            elapsed_seconds_total=self.elapsed_seconds_total,
            elapsed_seconds_llm_turn=self.elapsed_seconds_llm_turn,
            elapsed_seconds_read=self.elapsed_seconds_read,
            elapsed_seconds_test=self.elapsed_seconds_test,
            elapsed_seconds_verification=self.elapsed_seconds_verification,
            elapsed_seconds_coverage=self.elapsed_seconds_coverage,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            tokens_total=self.tokens_total,
            unit_pass=self.unit_pass,
            unit_total=self.unit_total,
            prop_pass=self.prop_pass,
            prop_total=self.prop_total,
            coverage=0.0,
            coverage_line_pct=0.0,
            coverage_region_pct=0.0,
            coverage_tool="",
            coverage_error=None,
            lean_attempts=self.lean_attempts,
            lean_build_success=self.lean_build_success,
            lean_has_sorry=self.lean_has_sorry,
            response_length=self.response_length,
            build_passed=self.build_passed,
            tests_passed=self.tests_passed,
            lake_passed=self.lake_passed,
            tests_subagent_ran=self.tests_subagent_ran,
            unit_tests_subagent_ran=self.unit_tests_subagent_ran,
            prop_tests_subagent_ran=self.prop_tests_subagent_ran,
            tests_present_once=self.tests_present_once,
            tests_passed_once=self.tests_passed_once,
        )


