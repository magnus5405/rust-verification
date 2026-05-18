from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Any

import pytest

from src.benchmark.benchmark import LlvmCoverageMetrics
from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import Pipeline, PipelineRecordOutcome
from src.benchmark.scoring import data as scoring_data
from src.benchmark.scoring.data import CommonBenchmarkDataCalculator
from src.benchmark.scoring.metrics import (
    SCORE_ALPHA,
    SCORE_BETA,
    FORMULA_VERSION,
    V1BenchmarkMetrics,
    V1BenchmarkMetricsCalculator,
    V1BenchmarkMeta,
    V1BenchmarkTiming,
    V1BenchmarkTokens,
    V1BenchmarkTests,
    V1BenchmarkTestSnapshot,
    V1BenchmarkTestAchievement,
    V1BenchmarkCoverage,
    V1BenchmarkLean,
    V1BenchmarkScoring,
    V1BenchmarkPipeline,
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
# Helpers
# ---------------------------------------------------------------------------


class FakePipelineState(Pipeline):
    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    def get_workspace(self) -> Path:
        return self._workspace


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


def _make_benchmark_root(
    tmp_path: Path,
    *,
    records: list[PipelineRecordOutcome] | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    llm_turn_elapsed: float = 0.0,
    response_text: str | None = None,
    input_type: str = "rust_code",
    verification_method: str | None = None,
) -> Path:
    """Create a minimal benchmark folder under *tmp_path* and return its root."""
    root = tmp_path / "bench"
    root.mkdir(parents=True, exist_ok=True)
    metrics_dir = root / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    outcome = BenchmarkSessionOutcome(
        pipeline_record=records or [],
        response_text=response_text,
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
    return root


def _make_calculator(
    tmp_path: Path,
    records: list[PipelineRecordOutcome] | None = None,
    input_tokens: int = 1000,
    output_tokens: int = 200,
    llm_turn_elapsed: float = 50.0,
    response_text: str | None = "response",
) -> CommonBenchmarkDataCalculator:
    root = _make_benchmark_root(
        tmp_path,
        records=records,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        llm_turn_elapsed=llm_turn_elapsed,
        response_text=response_text,
    )
    return CommonBenchmarkDataCalculator(root)


# ---------------------------------------------------------------------------
# Tests for V1BenchmarkMetrics dataclass serialization
# ---------------------------------------------------------------------------


class TestV1BenchmarkMetricsToDict:
    def test_empty_metrics_serializes(self) -> None:
        m = V1BenchmarkMetrics()
        d = m.to_dict()
        assert "meta" in d
        assert "timing" in d
        assert "tokens" in d
        assert "tests" in d
        assert "coverage" in d
        assert "lean" in d
        assert "scoring" in d
        assert "pipeline" in d

    def test_round_trip_via_json(self) -> None:
        m = V1BenchmarkMetrics(
            meta=V1BenchmarkMeta(
                benchmark_name="test",
                input_type="rust_code",
                model="test-model",
                timestamp="2026-01-01T00:00:00+00:00",
                task_id="square",
            ),
            timing=V1BenchmarkTiming(
                elapsed_seconds_total=100.0,
                elapsed_seconds_llm_turn=90.0,
                elapsed_seconds_read=0.5,
                elapsed_seconds_test=3.0,
                elapsed_seconds_lake_build=7.5,
                elapsed_seconds_coverage=0.66,
            ),
            tokens=V1BenchmarkTokens(
                input_tokens=1000,
                output_tokens=200,
                tokens_total=1200,
            ),
            tests=V1BenchmarkTests(
                snapshot=V1BenchmarkTestSnapshot(
                    unit_pass=8, unit_total=8, prop_pass=5, prop_total=5
                ),
                achievement=V1BenchmarkTestAchievement(
                    unit_pass=8, unit_total=8, prop_pass=5, prop_total=5,
                    tests_passed_once=True,
                ),
            ),
            coverage=V1BenchmarkCoverage(
                coverage=1.0,
                coverage_line_pct=1.0,
                coverage_region_pct=1.0,
                coverage_tool="cargo-llvm-cov",
            ),
            lean=V1BenchmarkLean(
                lean_attempts=1,
                lean_build_success=True,
                lean_build_success_achieved=True,
                lean_has_sorry=False,
                lean_valid=True,
            ),
            scoring=V1BenchmarkScoring(
                quality=0.5,
                score=0.43,
                quality_lean=0.5,
                quality_unit=0.0,
                quality_prop=0.0,
                efficiency_denominator=1.16,
                efficiency_log_tokens_term=0.11,
                efficiency_log_time_term=0.05,
            ),
            model="test-model",
            elapsed_seconds=90.0,
            input_tokens=1000,
            output_tokens=200,
            response_length=100,
            pipeline=V1BenchmarkPipeline(
                build_passed=True,
                tests_passed=True,
                lake_passed=True,
                tests_passed_once=True,
                tests_present_once=True,
            ),
        )
        d = m.to_dict()
        # Verify it's valid JSON
        json_str = json.dumps(d)
        parsed = json.loads(json_str)
        assert parsed["meta"]["benchmark_name"] == "test"
        assert parsed["tokens"]["input_tokens"] == 1000
        assert parsed["lean"]["lean_valid"] is True
        assert parsed["scoring"]["formula_version"] == FORMULA_VERSION


# ---------------------------------------------------------------------------
# Tests for V1BenchmarkMetricsCalculator
# ---------------------------------------------------------------------------


class TestV1BenchmarkMetricsCalculator:
    def test_calculate_metrics_basic(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, duration_seconds=0.1, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, duration_seconds=3.0, timestamp_milliseconds=5000),
            _record("lake_build", exit_code=0, duration_seconds=7.5, timestamp_milliseconds=10000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        assert metrics.meta.timestamp != ""

        assert metrics.timing.elapsed_seconds_total == 9.0
        assert metrics.timing.elapsed_seconds_llm_turn == 50.0
        assert metrics.timing.elapsed_seconds_test == 3.0
        assert metrics.timing.elapsed_seconds_lake_build == 7.5

        assert metrics.tokens.input_tokens == 1000
        assert metrics.tokens.output_tokens == 200
        assert metrics.tokens.tokens_total == 1200

        assert metrics.lean.lean_attempts == 1
        assert metrics.lean.lean_build_success is True
        assert metrics.lean.lean_build_success_achieved is True

        assert metrics.pipeline.build_passed is True
        assert metrics.pipeline.tests_passed is True
        assert metrics.pipeline.lake_passed is True

        assert metrics.elapsed_seconds == 50.0
        assert metrics.input_tokens == 1000
        assert metrics.output_tokens == 200
        assert metrics.response_length == 8

    def test_scoring_values_are_computed(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, duration_seconds=0.1, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, duration_seconds=3.0, timestamp_milliseconds=5000),
            _record("lake_build", exit_code=0, duration_seconds=7.5, timestamp_milliseconds=10000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        s = metrics.scoring
        assert s.formula_version == FORMULA_VERSION
        assert s.score_alpha == SCORE_ALPHA
        assert s.score_beta == SCORE_BETA
        assert 0.0 <= s.quality <= 1.0
        assert 0.0 <= s.score <= 1.0
        assert s.efficiency_denominator > 0

    def test_test_counts_populate_snapshot_and_achievement(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=0, duration_seconds=3.0, timestamp_milliseconds=1000),
            _record("lake_build", exit_code=0, duration_seconds=7.5, timestamp_milliseconds=5000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        (root / "benchmark.log").write_text(
            "\n".join(
                [
                    "     Running tests/test_unit.rs (target/debug/deps/test_unit)",
                    "test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
                    "     Running tests/test_prop.rs (target/debug/deps/test_prop)",
                    "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
                ]
            ),
            encoding="utf-8",
        )

        common = CommonBenchmarkDataCalculator(root)
        metrics = V1BenchmarkMetricsCalculator(common).calculate_metrics()

        assert metrics.tests.snapshot.unit_pass == 9
        assert metrics.tests.snapshot.unit_total == 9
        assert metrics.tests.snapshot.prop_pass == 4
        assert metrics.tests.snapshot.prop_total == 4
        assert metrics.tests.achievement.unit_pass == 9
        assert metrics.tests.achievement.unit_total == 9
        assert metrics.tests.achievement.prop_pass == 4
        assert metrics.tests.achievement.prop_total == 4
        assert metrics.scoring.quality_unit > 0
        assert metrics.scoring.quality_prop > 0

    def test_failed_tests_keep_snapshot_without_achievement(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_test", exit_code=101, duration_seconds=3.0, timestamp_milliseconds=1000),
        ]
        root = _make_benchmark_root(tmp_path, records=records)
        (root / "benchmark.log").write_text(
            "\n".join(
                [
                    "     Running tests/test_unit.rs (target/debug/deps/test_unit)",
                    "test result: FAILED. 7 passed; 2 failed; 0 ignored; 0 measured; 0 filtered out",
                    "     Running tests/test_prop.rs (target/debug/deps/test_prop)",
                    "test result: FAILED. 3 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out",
                ]
            ),
            encoding="utf-8",
        )

        common = CommonBenchmarkDataCalculator(root)
        metrics = V1BenchmarkMetricsCalculator(common).calculate_metrics()

        assert metrics.tests.snapshot.unit_pass == 7
        assert metrics.tests.snapshot.unit_total == 9
        assert metrics.tests.snapshot.prop_pass == 3
        assert metrics.tests.snapshot.prop_total == 4
        assert metrics.tests.achievement.unit_pass is None
        assert metrics.tests.achievement.prop_pass is None
        assert metrics.scoring.quality_unit == 0.0
        assert metrics.scoring.quality_prop == 0.0

    def test_scoring_with_coverage_info(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=5000),
            _record("lake_build", exit_code=0, timestamp_milliseconds=10000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        # Coverage comes from the autouse mock (0.85 / 0.85 / 0.80)
        assert metrics.coverage.coverage == 0.85
        assert metrics.coverage.coverage_line_pct == 0.85
        assert metrics.coverage.coverage_region_pct == 0.80
        assert metrics.coverage.coverage_tool == "cargo-llvm-cov"
        assert metrics.coverage.coverage_error is None

    def test_scoring_with_failed_build(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=1, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=1, timestamp_milliseconds=5000),
            _record("lake_build", exit_code=1, timestamp_milliseconds=10000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        assert metrics.pipeline.build_passed is False
        assert metrics.pipeline.tests_passed is False
        assert metrics.pipeline.lake_passed is False
        assert metrics.lean.lean_build_success is False
        assert metrics.lean.lean_valid is False

    def test_scoring_with_multiple_lake_attempts(self, tmp_path: Path) -> None:
        records = [
            _record("lake_build", exit_code=1, timestamp_milliseconds=1000),
            _record("lake_build", exit_code=1, timestamp_milliseconds=2000),
            _record("lake_build", exit_code=0, timestamp_milliseconds=3000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        assert metrics.lean.lean_attempts == 3
        assert metrics.lean.lean_build_success is True
        # Quality should be lower due to multiple attempts
        assert metrics.scoring.quality_lean < 0.5

    def test_subagent_flags(self, tmp_path: Path) -> None:
        records = [
            _record("subagent_generate_rust_tests"),
            _record("subagent_write_rust_tests"),
            _record("subagent_write_rust_property_tests"),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        assert metrics.pipeline.tests_subagent_ran is True
        assert metrics.pipeline.unit_tests_subagent_ran is True
        assert metrics.pipeline.prop_tests_subagent_ran is True

    def test_pipeline_stages_included(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, timestamp_milliseconds=5000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()

        assert len(metrics.pipeline.stages) == 2
        assert metrics.pipeline.stages[0]["tool_name"] == "cargo_build"
        assert metrics.pipeline.stages[1]["tool_name"] == "cargo_test"

    def test_to_dict_matches_metrics_json_schema(self, tmp_path: Path) -> None:
        records = [
            _record("cargo_build", exit_code=0, duration_seconds=0.1, timestamp_milliseconds=1000),
            _record("cargo_test", exit_code=0, duration_seconds=3.0, timestamp_milliseconds=5000),
            _record("lake_build", exit_code=0, duration_seconds=7.5, timestamp_milliseconds=10000),
        ]
        common = _make_calculator(tmp_path, records)
        calc = V1BenchmarkMetricsCalculator(common)
        metrics = calc.calculate_metrics()
        d = metrics.to_dict()

        # Check all top-level keys from the metrics.json schema
        expected_keys = {
            "meta", "timing", "tokens", "tests", "coverage",
            "lean", "scoring", "model", "elapsed_seconds",
            "input_tokens", "output_tokens", "response_length", "pipeline",
        }
        assert set(d.keys()) == expected_keys

        # Check meta sub-keys
        assert set(d["meta"].keys()) == {"benchmark_name", "input_type", "model", "timestamp", "task_id"}

        # Check timing sub-keys
        timing_keys = {
            "elapsed_seconds_total", "elapsed_seconds_llm_turn",
            "elapsed_seconds_read", "elapsed_seconds_build_initial",
            "elapsed_seconds_build_annotated", "elapsed_seconds_generate_tests",
            "elapsed_seconds_test", "elapsed_seconds_hax_annotation",
            "elapsed_seconds_hax_translation", "elapsed_seconds_lake_build",
            "elapsed_seconds_coverage",
        }
        assert set(d["timing"].keys()) == timing_keys

        # Check scoring sub-keys
        scoring_keys = {
            "quality", "score", "quality_lean", "quality_unit", "quality_prop",
            "efficiency_denominator", "efficiency_log_tokens_term",
            "efficiency_log_time_term", "score_alpha", "score_beta", "formula_version",
        }
        assert set(d["scoring"].keys()) == scoring_keys

        # Check pipeline sub-keys
        pipeline_keys = {
            "build_passed", "tests_passed", "hax_passed", "lake_passed",
            "tests_subagent_ran", "unit_tests_subagent_ran", "prop_tests_subagent_ran",
            "hax_subagent_ran", "tests_present_once", "tests_passed_once",
            "hax_annotations_present_once", "stages",
        }
        assert set(d["pipeline"].keys()) == pipeline_keys


# ---------------------------------------------------------------------------
# Integration test with BenchmarkController._persist_v1_benchmark_metrics
# ---------------------------------------------------------------------------


class TestBenchmarkControllerIntegration:
    """Integration test: verify that _persist_v1_benchmark_metrics generates
    a valid metrics.json from the test158 fixture outcome."""

    @pytest.mark.asyncio
    async def test_persist_v1_metrics_from_fixture_outcome(
        self, tmp_path: Path
    ) -> None:
        """Copy the test158 fixture outcome, call _persist_v1_benchmark_metrics,
        and verify metrics.json is generated correctly."""
        import shutil

        from src.benchmark.orchestration.benchmark_controller import BenchmarkController
        from src.benchmark.orchestration.benchmark_data import (
            BenchmarkConfiguration,
            BenchmarkTurnType,
            PipelineType,
            TaskConfiguration,
        )
        from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
        from src.models.config.config import (
            ModelConfiguration,
            ModelProfile,
            ProviderConfig,
            SDKProviderKind,
            WireApiKind,
        )
        from src.utils.client_id import SDKClientKind

        # --- Set up workspace from fixture ---
        fixture_dir = Path(__file__).resolve().parent / "fixtures" / "test158"
        assert fixture_dir.is_dir(), f"Fixture not found: {fixture_dir}"

        workspace = tmp_path / "test158"
        workspace.mkdir(parents=True)
        (workspace / "metrics").mkdir(parents=True)

        # Copy the outcome.json and config.yaml
        shutil.copy2(
            fixture_dir / "metrics" / "outcome.json",
            workspace / "metrics" / "outcome.json",
        )
        shutil.copy2(
            fixture_dir / "config.yaml",
            workspace / "config.yaml",
        )
        # Create minimal directory structure needed by sorry scanning
        (workspace / "proofs").mkdir(parents=True, exist_ok=True)
        (workspace / "src").mkdir(parents=True, exist_ok=True)
        (workspace / "tests").mkdir(parents=True, exist_ok=True)

        # --- Build configuration ---
        model_config = ModelConfiguration(
            model_name="fake-model",
            provider=ProviderConfig(
                provider_id="copilot",
                provider_kind=SDKProviderKind.COPILOT,
                wire_api=WireApiKind.COMPLETIONS,
                api_key=None,
                base_url=None,
            ),
            client_id=SDKClientKind.COPILOT_CLIENT,
        )

        task_config = TaskConfiguration(
            task_id="double",
            benchmark_name="test158",
            task_type=PipelineType.RUST_CODE_AENEAS,
            turn_type=BenchmarkTurnType.CONTINUOUS,
            verification_method="aeneas",
            input_type="rust_code",
        )

        config = BenchmarkConfiguration(
            models=ModelProfile(
                profile_id="fake_client",
                main_model=model_config,
            ),
            task=task_config,
            workspace_root=tmp_path,
            max_retries=0,
        )

        # --- Load the outcome ---
        outcome = BenchmarkSessionOutcome.load_from_json(
            workspace / "metrics" / "outcome.json"
        )

        # --- Call _persist_v1_benchmark_metrics directly ---
        controller = BenchmarkController(callback=lambda _msg: None)
        await controller._persist_v1_benchmark_metrics(config, workspace, outcome)

        # --- Verify metrics.json was generated ---
        metrics_path = workspace / "results" / "metrics.json"
        assert metrics_path.is_file(), f"metrics.json not found at {metrics_path}"

        with open(metrics_path, "r", encoding="utf-8") as f:
            saved = json.load(f)

        # Verify key fields
        assert saved["tokens"]["input_tokens"] == 1838523
        assert saved["tokens"]["output_tokens"] == 17957
        assert saved["lean"]["lean_attempts"] == 1
        assert saved["lean"]["lean_build_success"] is True
        assert saved["pipeline"]["build_passed"] is True
        assert saved["pipeline"]["tests_passed"] is True
        assert saved["pipeline"]["tests_subagent_ran"] is True
        assert "scoring" in saved
        assert saved["scoring"]["formula_version"] == FORMULA_VERSION
        assert 0.0 <= saved["scoring"]["quality"] <= 1.0
        assert 0.0 <= saved["scoring"]["score"] <= 1.0


# ---------------------------------------------------------------------------
# Tests for calculate_and_save
# ---------------------------------------------------------------------------


class TestCalculateAndSave:
    @pytest.mark.asyncio
    async def test_calculate_and_save_from_fixture(self, tmp_path: Path) -> None:
        """Load the test158 fixture outcome and calculate/save metrics."""
        fixture_dir = Path(__file__).resolve().parent / "fixtures" / "test158"
        outcome_path = fixture_dir / "metrics" / "outcome.json"
        assert outcome_path.is_file(), f"Fixture not found: {outcome_path}"

        # Copy the small, source-like parts of the fixture into tmp_path so the
        # test can write results even when the repository checkout is read-only.
        workspace = tmp_path / "test158"
        shutil.copytree(
            fixture_dir,
            workspace,
            ignore=shutil.ignore_patterns("results", "target"),
        )

        metrics = await V1BenchmarkMetricsCalculator.calculate_and_save(
            workspace=workspace,
        )

        # Verify the metrics were calculated
        assert metrics.tokens.input_tokens == 1838523
        assert metrics.tokens.output_tokens == 17957
        assert metrics.lean.lean_attempts == 1
        assert metrics.lean.lean_build_success is True
        assert metrics.pipeline.build_passed is True
        assert metrics.pipeline.tests_passed is True
        assert metrics.pipeline.tests_subagent_ran is True

        # Verify metrics.json was saved
        metrics_path = workspace / "results" / "metrics.json"
        assert metrics_path.is_file()

        # Verify the saved JSON is valid and matches
        with open(metrics_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        assert saved["tokens"]["input_tokens"] == 1838523
        assert saved["lean"]["lean_attempts"] == 1
        assert saved["scoring"]["formula_version"] == FORMULA_VERSION

    @pytest.mark.asyncio
    async def test_calculate_and_save_empty_pipeline(self, tmp_path: Path) -> None:
        """Test with an empty pipeline record."""
        workspace = tmp_path / "empty_benchmark"
        workspace.mkdir(parents=True)
        (workspace / "metrics").mkdir(parents=True)

        # Create a minimal outcome.json
        outcome = BenchmarkSessionOutcome(
            pipeline_record=[],
            input_tokens=0,
            output_tokens=0,
        )
        outcome_path = workspace / "metrics" / "outcome.json"
        outcome.save_as_json(outcome_path)

        # Write a minimal config.yaml
        (workspace / "config.yaml").write_text(
            "name: empty\n"
            "input:\n"
            "  type: rust_code\n"
            "  file: input.rs\n"
            "generator: {generate_tests: true, generate_specs: true, generate_proofs: true, max_retries_per_step: 3}\n"
            "verifier: {verification_method: aeneas, backends: [lean], hax_timeout_seconds: 120, lean_timeout_seconds: 600}\n"
            "reporting: {save_logs: true, save_metrics: true}\n",
            encoding="utf-8",
        )

        metrics = await V1BenchmarkMetricsCalculator.calculate_and_save(
            workspace=workspace,
        )

        assert metrics.tokens.input_tokens == 0
        assert metrics.lean.lean_attempts == 0
        assert metrics.lean.lean_build_success is False
        assert metrics.pipeline.build_passed is False

        # Verify metrics.json was saved
        assert (workspace / "results" / "metrics.json").is_file()


# ---------------------------------------------------------------------------
# Tests for scoring formula correctness
# ---------------------------------------------------------------------------


class TestScoringFormulas:
    def test_compute_rates_perfect(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        ur, pr = calc._compute_rates(8, 8, 5, 5)
        assert ur == 1.0
        assert pr == 1.0

    def test_compute_rates_zero_total(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        ur, pr = calc._compute_rates(0, 0, 0, 0)
        assert ur == 0.0
        assert pr == 0.0

    def test_compute_rates_partial(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        ur, pr = calc._compute_rates(5, 10, 3, 5)
        assert ur == 0.5
        assert pr == 0.6

    def test_compute_quality_perfect(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        q = calc._compute_quality(
            lean_attempts=1,
            lean_valid=True,
            unit_rate=1.0,
            prop_rate=1.0,
            coverage=1.0,
        )
        assert q == 1.0

    def test_compute_quality_lean_failed(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        q = calc._compute_quality(
            lean_attempts=1,
            lean_valid=False,
            unit_rate=1.0,
            prop_rate=1.0,
            coverage=1.0,
        )
        assert q == 0.5  # Only test_cov_term contributes

    def test_compute_quality_multiple_attempts(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        q = calc._compute_quality(
            lean_attempts=3,
            lean_valid=True,
            unit_rate=1.0,
            prop_rate=1.0,
            coverage=1.0,
        )
        # lean_term = 0.5/3 = 0.166..., test_cov_term = 0.5
        assert math.isclose(q, 0.5 / 3 + 0.5)

    def test_compute_score_basic(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        s = calc._compute_score(
            quality=1.0,
            tokens_total=1000,
            elapsed_seconds_total=100.0,
        )
        expected_denom = 1.0 + SCORE_ALPHA * math.log1p(1000) + SCORE_BETA * math.log1p(100.0)
        assert math.isclose(s, 1.0 / expected_denom)

    def test_compute_score_zero_quality(self, tmp_path: Path) -> None:
        calc = V1BenchmarkMetricsCalculator(_make_calculator(tmp_path))
        s = calc._compute_score(
            quality=0.0,
            tokens_total=1000,
            elapsed_seconds_total=100.0,
        )
        assert s == 0.0
