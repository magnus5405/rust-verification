from dataclasses import dataclass
from typing import Optional


@dataclass
class CommonBenchmarkDataPayload():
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
  lean_build_success_achieved: bool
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

  def __init__(
    self,
    benchmark_name: str,
    input_type: str,
    model: str,
    timestamp: str,
    task_id: str,
    verification_method: str,
    elapsed_seconds_total: float,
    elapsed_seconds_llm_turn: float,
    elapsed_seconds_read: float,
    elapsed_seconds_test: float,
    elapsed_seconds_verification: float,
    elapsed_seconds_coverage: float,
    input_tokens: int,
    output_tokens: int,
    tokens_total: int,
    unit_pass: int,
    unit_total: int,
    prop_pass: int,
    prop_total: int,
    coverage: float,
    coverage_line_pct: float,
    coverage_region_pct: float,
    coverage_tool: str,
    coverage_error: Optional[str],
    lean_attempts: int,
    lean_build_success: bool,
    lean_build_success_achieved: bool,
    lean_has_sorry: bool,
    lean_valid: bool,
    response_length: int,
    build_passed: bool,
    tests_passed: bool,
    lake_passed: bool,
    tests_subagent_ran: bool,
    unit_tests_subagent_ran: bool,
    prop_tests_subagent_ran: bool,
    tests_present_once: bool,
    tests_passed_once: bool,
  ) -> None:
    self.benchmark_name = benchmark_name
    self.input_type = input_type
    self.model = model
    self.timestamp = timestamp
    self.task_id = task_id
    self.verification_method = verification_method
    self.elapsed_seconds_total = elapsed_seconds_total
    self.elapsed_seconds_llm_turn = elapsed_seconds_llm_turn
    self.elapsed_seconds_read = elapsed_seconds_read
    self.elapsed_seconds_test = elapsed_seconds_test
    self.elapsed_seconds_verification = elapsed_seconds_verification
    self.elapsed_seconds_coverage = elapsed_seconds_coverage
    self.input_tokens = input_tokens
    self.output_tokens = output_tokens
    self.tokens_total = tokens_total
    self.unit_pass = unit_pass
    self.unit_total = unit_total
    self.prop_pass = prop_pass
    self.prop_total = prop_total
    self.coverage = coverage
    self.coverage_line_pct = coverage_line_pct
    self.coverage_region_pct = coverage_region_pct
    self.coverage_tool = coverage_tool
    self.coverage_error = coverage_error
    self.lean_attempts = lean_attempts
    self.lean_build_success = lean_build_success
    self.lean_build_success_achieved = lean_build_success_achieved
    self.lean_has_sorry = lean_has_sorry
    self.lean_valid = lean_valid
    self.response_length = response_length
    self.build_passed = build_passed
    self.tests_passed = tests_passed
    self.lake_passed = lake_passed
    self.tests_subagent_ran = tests_subagent_ran
    self.unit_tests_subagent_ran = unit_tests_subagent_ran
    self.prop_tests_subagent_ran = prop_tests_subagent_ran
    self.tests_present_once = tests_present_once
    self.tests_passed_once = tests_passed_once

