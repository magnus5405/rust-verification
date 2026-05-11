from dataclasses import dataclass
from typing import Optional


@dataclass
class CommonBenchmarkData():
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
  model: str
  input_tokens: int
  output_tokens: int
  response_length: int
  build_passed: bool
  tests_passed: bool
  lake_passed: bool
  tests_subagent_ran: bool
  unit_tests_subagent_ran: bool
  prop_tests_subagent_ran: bool
  tests_present_once: bool
  tests_passed_once: bool