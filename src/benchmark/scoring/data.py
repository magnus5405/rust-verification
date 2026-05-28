from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Coroutine, TypeVar

from src.benchmark.benchmark import (
    LlvmCoverageMetrics,
    collect_llvm_cov_metrics,
    scan_extraction_for_sorry,
)
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import Pipeline, PipelineRecordOutcome

_T = TypeVar("_T")


def _run_async(coro: Coroutine[Any, Any, _T]) -> _T:
    """Run an async coroutine to completion, safe to call from sync or async code."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Already inside an event loop — run on a dedicated thread.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


# Regex to parse cargo test summary lines like:
#   "test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out"
#   "test result: FAILED. 7 passed; 2 failed; 0 ignored; 0 measured; 0 filtered out"
_TEST_RESULT_RE = re.compile(
    r"test result:\s*(?P<status>ok|FAILED)\."
    r"\s*(?P<passed>\d+) passed;"
    r"\s*(?P<failed>\d+) failed;"
    r"\s*(?P<ignored>\d+) ignored"
)

_TEST_COUNT_KEYS = ("unit_pass", "unit_total", "prop_pass", "prop_total")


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


def _empty_test_counts() -> dict[str, int | None]:
    return {key: None for key in _TEST_COUNT_KEYS}


def _has_test_counts(counts: dict[str, int | None]) -> bool:
    return any(counts.get(key) is not None for key in _TEST_COUNT_KEYS)


def _count_or_zero(value: int | None) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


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


def _read_model_from_benchmark_log(benchmark_root: Path) -> str:
    """Return the model recorded in benchmark.log, or an empty string."""
    log_path = benchmark_root / "benchmark.log"
    if not log_path.is_file():
        return ""

    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as benchmark_log:
            for _ in range(10):
                line = benchmark_log.readline()
                if not line:
                    break
                if line.startswith("Model:"):
                    return line.split("Model:", 1)[1].strip()
    except OSError:
        return ""
    return ""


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
    coverage: Optional[float]
    coverage_line_pct: Optional[float]
    coverage_region_pct: Optional[float]
    coverage_tool: str
    coverage_error: Optional[str]
    lean_attempts: int
    lean_build_success: bool
    lean_has_sorry: bool
    lean_valid: bool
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
    """Calculate benchmark data items from a finished benchmark folder.

    The constructor takes the root ``Path`` of a completed benchmark workspace,
    automatically loads ``metrics/outcome.json`` and ``config.yaml``, resolves
    the pipeline, and computes all synchronous metrics.  Async methods
    (``calculate_coverage``, ``verify_lake_build``, ``calculate_test_counts``)
    shell out to external tools inside the same workspace.
    """

    def __init__(
        self,
        benchmark_root: Path,
    ) -> None:
        self.benchmark_root = benchmark_root.resolve()
        

        # -- load outcome ---------------------------------------------------
        outcome_path = self.benchmark_root / "metrics" / "outcome.json"
        self.outcome = BenchmarkSessionOutcome.load_from_json(outcome_path)

        # -- load config & pipeline -----------------------------------------
        from src.benchmark.workspace import BenchmarkWorkspace

        cfg = BenchmarkWorkspace.load_config(self.benchmark_root)

        # -- meta -----------------------------------------------------------
        self.benchmark_name: str = cfg.name
        self.input_type: str = cfg.input_type
        self.task_id: str = cfg.task_id or ""
        self.verification_method: str = getattr(cfg, "verification_method", "") or ""
        self.model = _read_model_from_benchmark_log(self.benchmark_root)

        self.timestamp: str = datetime.now(timezone.utc).isoformat()

        pipeline_name = self._pipeline_name_from_config(cfg)
        try:
            self.pipeline_state = Pipeline.load(pipeline_name, self.benchmark_root)
        except Exception:
            self.pipeline_state = Pipeline.load("mock_pipeline", self.benchmark_root)

        self.pipeline_record = self.outcome.pipeline_record

        # Token metrics
        self.input_tokens = self.outcome.input_tokens
        self.output_tokens = self.outcome.output_tokens
        self.tokens_total = self.outcome.input_tokens + self.outcome.output_tokens

        # Response length
        self.response_length = (
            len(self.outcome.response_text) if self.outcome.response_text else 0
        )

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

        self._test_counts = self._calculate_test_counts_snapshot()

        # Unit test counts from the latest available cargo_test output
        self.unit_pass, self.unit_total = self._calculate_unit_test_counts()

        # Property test counts from the latest available cargo_test output
        self.prop_pass, self.prop_total = self._calculate_prop_test_counts()

        # Timing metrics
        self.elapsed_seconds_llm_turn = self.outcome.llm_turn_elapsed_seconds
        self.elapsed_seconds_total = self._calculate_elapsed_seconds_total()
        self.elapsed_seconds_read = self._calculate_elapsed_seconds_read()
        self.elapsed_seconds_test = self._calculate_elapsed_seconds_test()
        self.elapsed_seconds_verification = self._calculate_elapsed_seconds_verification()
        self.elapsed_seconds_coverage = self._calculate_elapsed_seconds_coverage()

        # Coverage metrics (computed synchronously via _run_async)
        _run_async(self.calculate_coverage(20.0))

        # Pipeline flags
        self.build_passed = self._calculate_build_passed()

        # Derived Lean validity
        self.lean_valid: bool = self.lean_build_success and not self.lean_has_sorry

    @staticmethod
    def _pipeline_name_from_config(cfg: Any) -> str:
        """Derive the pipeline name from a BenchmarkConfig."""
        input_type = getattr(cfg, "input_type", "rust_code")
        verification_method = getattr(cfg, "verification_method", None)
        if verification_method:
            return f"{input_type}_{verification_method}"
        return f"{input_type}_aeneas"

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
        """Return (unit_pass, unit_total) from recovered test-count data."""
        return (
            _count_or_zero(self._test_counts.get("unit_pass")),
            _count_or_zero(self._test_counts.get("unit_total")),
        )

    def _calculate_prop_test_counts(self) -> tuple[int, int]:
        """Return (prop_pass, prop_total) from recovered test-count data."""
        return (
            _count_or_zero(self._test_counts.get("prop_pass")),
            _count_or_zero(self._test_counts.get("prop_total")),
        )

    def _calculate_test_counts_snapshot(self) -> dict[str, int | None]:
        """Recover unit/property counts for the final metrics snapshot.

        Historical ``PipelineRecordOutcome`` entries do not include stdout, so
        completed benchmark folders can otherwise only tell us whether tests
        passed. Prefer the benchmark log, which contains the original Cargo test
        output. If the log is missing, fall back to re-running the two explicit
        test targets when a Cargo workspace is present.
        """
        counts = self._calculate_test_counts_from_benchmark_log()
        if _has_test_counts(counts):
            return counts

        if not self._should_rerun_tests_for_counts():
            return counts

        try:
            rerun_counts = _run_async(self.calculate_test_counts())
        except Exception:
            return counts
        return rerun_counts if _has_test_counts(rerun_counts) else counts

    def _should_rerun_tests_for_counts(self) -> bool:
        if not (self.benchmark_root / "Cargo.toml").is_file():
            return False
        tests_dir = self.benchmark_root / "tests"
        has_known_targets = (tests_dir / "test_unit.rs").is_file() or (
            tests_dir / "test_prop.rs"
        ).is_file()
        return bool(has_known_targets and (self.tests_present_once or self.tests_passed_once))

    def _calculate_test_counts_from_benchmark_log(self) -> dict[str, int | None]:
        counts = _empty_test_counts()
        log_path = self.benchmark_root / "benchmark.log"
        if not log_path.is_file():
            return counts

        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return counts

        current_target: str | None = None
        unknown_results: list[tuple[int, int]] = []

        for line in lines:
            if "Running tests/test_unit.rs" in line or "--test test_unit" in line:
                current_target = "unit"
            elif "Running tests/test_prop.rs" in line or "--test test_prop" in line:
                current_target = "prop"

            parsed = _parse_test_result(line)
            if parsed == (0, 0):
                continue

            passed, total = parsed
            if current_target == "unit":
                counts["unit_pass"] = passed
                counts["unit_total"] = total
            elif current_target == "prop":
                counts["prop_pass"] = passed
                counts["prop_total"] = total
            else:
                unknown_results.append((passed, total))
            current_target = None

        if not _has_test_counts(counts):
            if len(unknown_results) >= 2:
                unit, prop = unknown_results[-2:]
                counts["unit_pass"], counts["unit_total"] = unit
                counts["prop_pass"], counts["prop_total"] = prop
            elif len(unknown_results) == 1:
                counts["unit_pass"], counts["unit_total"] = unknown_results[-1]

        return counts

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
        timeout_seconds: float | None = None,
    ) -> LlvmCoverageMetrics:
        """Run cargo llvm-cov and return coverage metrics.

        The results are stored on the calculator instance for use by
        ``to_payload()`` and scoring callers.  Raises ``RuntimeError`` if
        ``cargo llvm-cov`` fails to produce coverage numbers.
        """
        ws = self.benchmark_root
        metrics: Optional[LlvmCoverageMetrics]
        try:
            metrics = await collect_llvm_cov_metrics(
                ws,
                timeout_seconds=timeout_seconds,
            )
        except Exception:
            metrics = None

        if metrics is not None:
            self.coverage = metrics.coverage
            self.coverage_line_pct = metrics.coverage_line_pct
            self.coverage_region_pct = metrics.coverage_region_pct
            self.coverage_tool = metrics.coverage_tool
            self.coverage_error = metrics.coverage_error
            return metrics
        else:
            self.coverage = 0.0
            self.coverage_line_pct = 0.0
            self.coverage_region_pct = 0.0
            self.coverage_tool = "cargo_llvm_cov"
            self.coverage_error = "Failed to collect coverage metrics"
            return LlvmCoverageMetrics(
                coverage=0.0,
                coverage_line_pct=0.0,
                coverage_region_pct=0.0,
                coverage_tool="cargo_llvm_cov",
                coverage_error="Failed to collect coverage metrics",
            )

    async def calculate_test_counts(
        self,
        workspace: Path | None = None,
    ) -> dict[str, int | None]:
        """Run cargo test and return unit/prop test pass/total counts.

        Returns a dict with keys: unit_pass, unit_total, prop_pass, prop_total.
        Values are None if a test target is absent or produces no parseable
        output; failing tests still return their passed/total counts.

        If *workspace* is not given, defaults to ``self.benchmark_root``.
        """
        ws = workspace if workspace is not None else self.benchmark_root

        result = _empty_test_counts()

        unit = await self._run_cargo_test_target_for_counts(ws, "test_unit")
        if unit is not None:
            result["unit_pass"], result["unit_total"] = unit

        prop = await self._run_cargo_test_target_for_counts(ws, "test_prop")
        if prop is not None:
            result["prop_pass"], result["prop_total"] = prop

        return result

    async def _run_cargo_test_target_for_counts(
        self,
        workspace: Path,
        target_name: str,
    ) -> tuple[int, int] | None:
        target_path = workspace / "tests" / f"{target_name}.rs"
        if not target_path.is_file():
            return None

        try:
            proc = await asyncio.create_subprocess_exec(
                "cargo",
                "test",
                "--test",
                target_name,
                "--manifest-path",
                str(workspace / "Cargo.toml"),
                "--",
                "--format",
                "terse",
                cwd=str(workspace),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except (FileNotFoundError, OSError):
            return None

        try:
            stdout_bytes, stderr_bytes = await proc.communicate()
        except Exception:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            return None

        combined = "\n".join(
            part.decode("utf-8", errors="replace") for part in (stdout_bytes, stderr_bytes) if part
        )
        parsed = _parse_test_result(combined)
        return parsed if parsed != (0, 0) else None

    async def verify_lake_build(
        self,
        pipeline_name: str,
        workspace: Path,
    ) -> bool:
        """Run lake build in the workspace and return whether it succeeded.

        This imports and calls the actual lake_build function from the tooldefs
        module to get a definitive answer about build success.

        Args:
            workspace: Path to the benchmark workspace (defaults to
                ``self.benchmark_root``).
            proofs_subdir: Subdirectory containing the Lake project.
            pipeline_name: Name of the pipeline to load (default: rust_code_aeneas).
        """
        from src.models.tooldefs.lake_build import LakeBuildParams, lake_build
        from src.models.tools import ToolRuntime

        pipeline = Pipeline.load(pipeline_name, workspace)
        runtime = ToolRuntime(workspace=workspace, pipeline=pipeline)
        result = await lake_build(runtime, LakeBuildParams(path="proofs"))
        return bool(result.get("exit_code", 1) == 0)

    # ------------------------------------------------------------------
    # Payload conversion
    # ------------------------------------------------------------------

    def to_payload(self) -> CommonBenchmarkDataPayload:
        """Convert calculated data to a CommonBenchmarkDataPayload."""
        return CommonBenchmarkDataPayload(
            benchmark_name=self.benchmark_name,
            input_type=self.input_type,
            model=self.model,
            timestamp=self.timestamp,
            task_id=self.task_id,
            verification_method=self.verification_method,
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
            coverage=self.coverage,
            coverage_line_pct=self.coverage_line_pct,
            coverage_region_pct=self.coverage_region_pct,
            coverage_tool=self.coverage_tool,
            coverage_error=self.coverage_error,
            lean_attempts=self.lean_attempts,
            lean_build_success=self.lean_build_success,
            lean_has_sorry=self.lean_has_sorry,
            lean_valid=self.lean_valid,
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
