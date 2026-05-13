from dataclasses import dataclass
from typing import Optional

from src.benchmark.benchmark import scan_extraction_for_sorry
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome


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
    """Calculate benchmark data items from a BenchmarkSessionOutcome."""
    """ This class takes a BenchmarkSessionOutcome (Now refactored as a full log of all tool calls and states
     in a benchmark run) and calculates common metrics used for computing benchmark scores. The final benchmark
     scores will then be calculated by another class such as the template V1BenchmarkMetricsCalculator, which
     calculates the V1 benchmark scores from these common metrics."""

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

        self.lean_attempts = self._calculate_lake_build_attempts()
        self.lean_build_success = self._calculate_lake_build_success()

        self.tests_subagent_ran = self._calculate_test_subagent_ran()
        self.unit_tests_subagent_ran = self._calculate_unit_test_subagent_ran()
        self.prop_tests_subagent_ran = self._calculate_prop_test_subagent_ran()

        self.tests_passed_once = self._calculate_tests_passed_once()

        # Timing metrics
        self.elapsed_seconds_llm_turn = outcome.llm_turn_elapsed_seconds

        # Pipeline flags calculated from pipeline_record
        self.build_passed = self._calculate_build_passed()

    def _calculate_lake_build_attempts(self) -> int:
        """Calculate the number of Lake build attempts in the pipeline record."""
        attempts = 0
        for record in self.pipeline_record:
            if record.tool_name == "lake_build":
                attempts += 1
        return attempts

    def _calculate_lake_build_success(self) -> bool:
        """Calculate whether any Lake build succeeded in the pipeline record."""
        for record in self.pipeline_record:
            if record.tool_name == "lake_build" and record.exit_code == 0:
                return True
        return False
    
    def _calculate_lake_has_sorry(self) -> bool:
        #this method could call the callable fn of the existing lake build tool,
        # and use other code already defined to scan for sorry declarations in the
        # generated code (avoid scanning for sorry in the Lean dependencies)
        #fake it
        work_space = self.pipeline_state.get_workspace()
        proofs_sub_dir = work_space / "proofs"
        return scan_extraction_for_sorry(work_space, proofs_sub_dir)

    def _calculate_tests_passed_once(self) -> bool:
        """Calculate whether tests passed at least once in the pipeline record."""
        for record in self.pipeline_record:
            if record.tool_name == "cargo_test" and record.exit_code == 0:
                return True
        return False

    def _calculate_test_subagent_ran(self) -> bool:
        """Calculate whether any test-writing subagent ran.
        
        Returns True if there is at least one tool call with a skill of "subagent_write_rust_tests"
        in the pipeline record.
        """
        for record in self.pipeline_record:
            if (
                "subagent_generate_rust_tests" in record.tool_name
            ):
                return True
        return False

    def _calculate_unit_test_subagent_ran(self) -> bool:
        """Calculate whether the unit test subagent ran.
        
        Returns True if there is at least one tool call with a skill of "subagent_write_rust_tests"
        and a tool name that includes "unit" in the pipeline record.
        """
        for record in self.pipeline_record:
            if (
                "subagent_write_rust_tests" in record.tool_name
            ):
                return True
        return False
    
    def _calculate_prop_test_subagent_ran(self) -> bool:
        """Calculate whether the property test subagent ran.
        
        Returns True if there is at least one tool call with a skill of "subagent_write_rust_tests"
        and a tool name that includes "prop" in the pipeline record.
        """
        for record in self.pipeline_record:
            if (
                "subagent_write_rust_property_tests" in record.tool_name
            ):
                return True
        return False

    def _calculate_build_passed(self) -> bool:
        """Calculate whether cargo_build succeeded at least once.
        
        Returns True if there is at least one successful cargo_build tool call
        (exit_code == 0) in the pipeline record.
        """
        for record in self.pipeline_record:
            if record.tool_name == "cargo_build" and record.exit_code == 0:
                return True
        return False

    def to_payload(self) -> CommonBenchmarkDataPayload:
        """Convert calculated data to a CommonBenchmarkDataPayload."""
        # TODO: Calculate remaining fields from pipeline_record and pipeline_state
        return CommonBenchmarkDataPayload(
            benchmark_name="",
            input_type="",
            model="",
            timestamp="",
            task_id="",
            verification_method="",
            elapsed_seconds_total=0.0,
            elapsed_seconds_llm_turn=self.elapsed_seconds_llm_turn,
            elapsed_seconds_read=0.0,
            elapsed_seconds_test=0.0,
            elapsed_seconds_verification=0.0,
            elapsed_seconds_coverage=0.0,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            tokens_total=self.tokens_total,
            unit_pass=0,
            unit_total=0,
            prop_pass=0,
            prop_total=0,
            coverage=0.0,
            coverage_line_pct=0.0,
            coverage_region_pct=0.0,
            coverage_tool="",
            coverage_error=None,
            lean_attempts=0,
            lean_build_success=False,
            lean_has_sorry=False,
            response_length=0,
            build_passed=self.build_passed,
            tests_passed=False,
            lake_passed=False,
            tests_subagent_ran=False,
            unit_tests_subagent_ran=False,
            prop_tests_subagent_ran=False,
            tests_present_once=False,
            tests_passed_once=False,
        )


