from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.benchmark.benchmark import LlvmCoverageMetrics
from src.benchmark.scoring.data import CommonBenchmarkDataCalculator

# ---------------------------------------------------------------------------
# Scoring constants (hard-coded per product choice)
# ---------------------------------------------------------------------------

SCORE_ALPHA = 0.01
SCORE_BETA = 0.01
FORMULA_VERSION = "1.0"


# ---------------------------------------------------------------------------
# V1 benchmark metrics dataclass (matches metrics.json schema)
# ---------------------------------------------------------------------------


@dataclass
class V1BenchmarkMeta:
    benchmark_name: str = ""
    input_type: str = ""
    model: str = ""
    timestamp: str = ""
    task_id: str = ""


@dataclass
class V1BenchmarkTiming:
    elapsed_seconds_total: float = 0.0
    elapsed_seconds_llm_turn: float = 0.0
    elapsed_seconds_read: float = 0.0
    elapsed_seconds_build_initial: float = 0.0
    elapsed_seconds_build_annotated: float = 0.0
    elapsed_seconds_generate_tests: float = 0.0
    elapsed_seconds_test: float = 0.0
    elapsed_seconds_hax_annotation: float = 0.0
    elapsed_seconds_hax_translation: float = 0.0
    elapsed_seconds_lake_build: float = 0.0
    elapsed_seconds_coverage: float = 0.0


@dataclass
class V1BenchmarkTokens:
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_total: int = 0


@dataclass
class V1BenchmarkTestSnapshot:
    unit_pass: Optional[int] = None
    unit_total: Optional[int] = None
    prop_pass: Optional[int] = None
    prop_total: Optional[int] = None


@dataclass
class V1BenchmarkTestAchievement:
    unit_pass: Optional[int] = None
    unit_total: Optional[int] = None
    prop_pass: Optional[int] = None
    prop_total: Optional[int] = None
    tests_passed_once: bool = False


@dataclass
class V1BenchmarkTests:
    snapshot: V1BenchmarkTestSnapshot = field(default_factory=V1BenchmarkTestSnapshot)
    achievement: V1BenchmarkTestAchievement = field(default_factory=V1BenchmarkTestAchievement)


@dataclass
class V1BenchmarkCoverage:
    coverage: Optional[float] = None
    coverage_line_pct: Optional[float] = None
    coverage_region_pct: Optional[float] = None
    coverage_tool: str = ""
    coverage_error: Optional[str] = None


@dataclass
class V1BenchmarkLean:
    lean_attempts: int = 0
    lean_build_success: bool = False
    lean_build_success_achieved: bool = False
    lean_has_sorry: bool = False
    lean_valid: bool = False


@dataclass
class V1BenchmarkScoring:
    quality: float = 0.0
    score: float = 0.0
    quality_lean: float = 0.0
    quality_unit: float = 0.0
    quality_prop: float = 0.0
    efficiency_denominator: float = 0.0
    efficiency_log_tokens_term: float = 0.0
    efficiency_log_time_term: float = 0.0
    score_alpha: float = SCORE_ALPHA
    score_beta: float = SCORE_BETA
    formula_version: str = FORMULA_VERSION


@dataclass
class V1BenchmarkPipeline:
    build_passed: bool = False
    tests_passed: bool = False
    hax_passed: bool = False
    lake_passed: bool = False
    tests_subagent_ran: bool = False
    unit_tests_subagent_ran: bool = False
    prop_tests_subagent_ran: bool = False
    hax_subagent_ran: bool = False
    tests_present_once: bool = False
    tests_passed_once: bool = False
    hax_annotations_present_once: bool = False
    stages: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class V1BenchmarkMetrics:
    """Full V1 benchmark metrics matching the metrics.json schema."""
    meta: V1BenchmarkMeta = field(default_factory=V1BenchmarkMeta)
    timing: V1BenchmarkTiming = field(default_factory=V1BenchmarkTiming)
    tokens: V1BenchmarkTokens = field(default_factory=V1BenchmarkTokens)
    tests: V1BenchmarkTests = field(default_factory=V1BenchmarkTests)
    coverage: V1BenchmarkCoverage = field(default_factory=V1BenchmarkCoverage)
    lean: V1BenchmarkLean = field(default_factory=V1BenchmarkLean)
    scoring: V1BenchmarkScoring = field(default_factory=V1BenchmarkScoring)
    model: str = ""
    elapsed_seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    response_length: int = 0
    pipeline: V1BenchmarkPipeline = field(default_factory=V1BenchmarkPipeline)

    def to_dict(self) -> dict[str, Any]:
        """Convert to a dict matching the metrics.json schema."""
        return {
            "meta": {
                "benchmark_name": self.meta.benchmark_name,
                "input_type": self.meta.input_type,
                "model": self.meta.model,
                "timestamp": self.meta.timestamp,
                "task_id": self.meta.task_id,
            },
            "timing": {
                "elapsed_seconds_total": round(self.timing.elapsed_seconds_total, 6),
                "elapsed_seconds_llm_turn": round(self.timing.elapsed_seconds_llm_turn, 6),
                "elapsed_seconds_read": round(self.timing.elapsed_seconds_read, 6),
                "elapsed_seconds_build_initial": round(self.timing.elapsed_seconds_build_initial, 6),
                "elapsed_seconds_build_annotated": round(self.timing.elapsed_seconds_build_annotated, 6),
                "elapsed_seconds_generate_tests": round(self.timing.elapsed_seconds_generate_tests, 6),
                "elapsed_seconds_test": round(self.timing.elapsed_seconds_test, 6),
                "elapsed_seconds_hax_annotation": round(self.timing.elapsed_seconds_hax_annotation, 6),
                "elapsed_seconds_hax_translation": round(self.timing.elapsed_seconds_hax_translation, 6),
                "elapsed_seconds_lake_build": round(self.timing.elapsed_seconds_lake_build, 6),
                "elapsed_seconds_coverage": round(self.timing.elapsed_seconds_coverage, 6),
            },
            "tokens": {
                "input_tokens": self.tokens.input_tokens,
                "output_tokens": self.tokens.output_tokens,
                "tokens_total": self.tokens.tokens_total,
            },
            "tests": {
                "snapshot": {
                    "unit_pass": self.tests.snapshot.unit_pass,
                    "unit_total": self.tests.snapshot.unit_total,
                    "prop_pass": self.tests.snapshot.prop_pass,
                    "prop_total": self.tests.snapshot.prop_total,
                },
                "achievement": {
                    "unit_pass": self.tests.achievement.unit_pass,
                    "unit_total": self.tests.achievement.unit_total,
                    "prop_pass": self.tests.achievement.prop_pass,
                    "prop_total": self.tests.achievement.prop_total,
                    "tests_passed_once": self.tests.achievement.tests_passed_once,
                },
            },
            "coverage": {
                "coverage": self.coverage.coverage,
                "coverage_line_pct": self.coverage.coverage_line_pct,
                "coverage_region_pct": self.coverage.coverage_region_pct,
                "coverage_tool": self.coverage.coverage_tool,
                "coverage_error": self.coverage.coverage_error,
            },
            "lean": {
                "lean_attempts": self.lean.lean_attempts,
                "lean_build_success": self.lean.lean_build_success,
                "lean_build_success_achieved": self.lean.lean_build_success_achieved,
                "lean_has_sorry": self.lean.lean_has_sorry,
                "lean_valid": self.lean.lean_valid,
            },
            "scoring": {
                "quality": round(self.scoring.quality, 8),
                "score": round(self.scoring.score, 8),
                "quality_lean": round(self.scoring.quality_lean, 8),
                "quality_unit": round(self.scoring.quality_unit, 8),
                "quality_prop": round(self.scoring.quality_prop, 8),
                "efficiency_denominator": round(self.scoring.efficiency_denominator, 8),
                "efficiency_log_tokens_term": round(self.scoring.efficiency_log_tokens_term, 8),
                "efficiency_log_time_term": round(self.scoring.efficiency_log_time_term, 8),
                "score_alpha": self.scoring.score_alpha,
                "score_beta": self.scoring.score_beta,
                "formula_version": self.scoring.formula_version,
            },
            "model": self.model,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "response_length": self.response_length,
            "pipeline": {
                "build_passed": self.pipeline.build_passed,
                "tests_passed": self.pipeline.tests_passed,
                "hax_passed": self.pipeline.hax_passed,
                "lake_passed": self.pipeline.lake_passed,
                "tests_subagent_ran": self.pipeline.tests_subagent_ran,
                "unit_tests_subagent_ran": self.pipeline.unit_tests_subagent_ran,
                "prop_tests_subagent_ran": self.pipeline.prop_tests_subagent_ran,
                "hax_subagent_ran": self.pipeline.hax_subagent_ran,
                "tests_present_once": self.pipeline.tests_present_once,
                "tests_passed_once": self.pipeline.tests_passed_once,
                "hax_annotations_present_once": self.pipeline.hax_annotations_present_once,
                "stages": self.pipeline.stages,
            },
        }


# ---------------------------------------------------------------------------
# V1BenchmarkMetricsCalculator
# ---------------------------------------------------------------------------


class V1BenchmarkMetricsCalculator:
    """Calculates V1 benchmark scores from common benchmark data.

    Takes a CommonBenchmarkDataCalculator (or its payload) and computes
    quality, score, and all derived metrics. Produces a V1BenchmarkMetrics
    dataclass that can be serialized to metrics.json.
    """

    def __init__(self, common_data: CommonBenchmarkDataCalculator) -> None:
        self._common = common_data

    # ------------------------------------------------------------------
    # Rate / quality / score formulas (ported from build_metrics_payload)
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_rates(
        unit_pass: int, unit_total: int, prop_pass: int, prop_total: int
    ) -> tuple[float, float]:
        unit_rate = (unit_pass / unit_total) if unit_total > 0 else 0.0
        prop_rate = (prop_pass / prop_total) if prop_total > 0 else 0.0
        return unit_rate, prop_rate

    @staticmethod
    def _compute_quality(
        *,
        lean_attempts: int,
        lean_valid: bool,
        unit_rate: float,
        prop_rate: float,
        coverage: float,
    ) -> float:
        denom = max(lean_attempts, 1)
        lean_term = (0.5 / denom) * (1.0 if lean_valid else 0.0)
        test_cov_term = 0.5 * (0.4 * unit_rate + 0.6 * prop_rate) * coverage
        return lean_term + test_cov_term

    @staticmethod
    def _compute_score(
        *, quality: float, tokens_total: int, elapsed_seconds_total: float
    ) -> float:
        t = max(tokens_total, 0)
        s = max(elapsed_seconds_total, 0.0)
        denom = 1.0 + SCORE_ALPHA * math.log1p(t) + SCORE_BETA * math.log1p(s)
        return quality / denom if denom > 0 else 0.0

    # ------------------------------------------------------------------
    # Main calculation
    # ------------------------------------------------------------------

    def calculate_metrics(
        self,
        *,
        benchmark_name: str = "",
        input_type: str = "",
        model: str = "",
        task_id: str = "",
        coverage_info: LlvmCoverageMetrics | None = None,
    ) -> V1BenchmarkMetrics:
        """Calculate full V1 benchmark metrics.

        Args:
            benchmark_name: Name of the benchmark.
            input_type: Input type (e.g. "rust_code").
            model: Model identifier string.
            task_id: Task definition ID.
            coverage_info: Optional coverage metrics from collect_llvm_cov_metrics.
        """
        c = self._common
        ts = datetime.now(timezone.utc).isoformat()

        # --- Coverage ---
        cov = coverage_info
        coverage_val = cov.coverage if cov is not None else None
        coverage_f = float(coverage_val) if isinstance(coverage_val, (int, float)) else 0.0

        # --- Test rates ---
        unit_rate, prop_rate = self._compute_rates(
            c.unit_pass, c.unit_total, c.prop_pass, c.prop_total
        )

        # --- Lean validity ---
        lean_valid = bool(c.lean_build_success and not c.lean_has_sorry)

        # --- Quality ---
        quality = self._compute_quality(
            lean_attempts=c.lean_attempts,
            lean_valid=lean_valid,
            unit_rate=unit_rate,
            prop_rate=prop_rate,
            coverage=coverage_f,
        )

        # --- Score ---
        wall = c.elapsed_seconds_total
        score = self._compute_score(
            quality=quality,
            tokens_total=c.tokens_total,
            elapsed_seconds_total=wall,
        )

        # --- Scoring breakdown ---
        lean_denom = max(c.lean_attempts, 1)
        quality_lean = (0.5 / float(lean_denom)) * (1.0 if lean_valid else 0.0)
        quality_unit = 0.5 * 0.4 * unit_rate * coverage_f
        quality_prop = 0.5 * 0.6 * prop_rate * coverage_f
        eff_log_tok = SCORE_ALPHA * math.log1p(max(c.tokens_total, 0))
        eff_log_time = SCORE_BETA * math.log1p(max(wall, 0.0))
        efficiency_denominator = 1.0 + eff_log_tok + eff_log_time

        return V1BenchmarkMetrics(
            meta=V1BenchmarkMeta(
                benchmark_name=benchmark_name,
                input_type=input_type,
                model=model,
                timestamp=ts,
                task_id=task_id,
            ),
            timing=V1BenchmarkTiming(
                elapsed_seconds_total=wall,
                elapsed_seconds_llm_turn=c.elapsed_seconds_llm_turn,
                elapsed_seconds_read=c.elapsed_seconds_read,
                elapsed_seconds_test=c.elapsed_seconds_test,
                elapsed_seconds_lake_build=c.elapsed_seconds_verification,
                elapsed_seconds_coverage=c.elapsed_seconds_coverage,
            ),
            tokens=V1BenchmarkTokens(
                input_tokens=c.input_tokens,
                output_tokens=c.output_tokens,
                tokens_total=c.tokens_total,
            ),
            tests=V1BenchmarkTests(
                snapshot=V1BenchmarkTestSnapshot(),
                achievement=V1BenchmarkTestAchievement(
                    unit_pass=c.unit_pass if c.unit_total > 0 else None,
                    unit_total=c.unit_total if c.unit_total > 0 else None,
                    prop_pass=c.prop_pass if c.prop_total > 0 else None,
                    prop_total=c.prop_total if c.prop_total > 0 else None,
                    tests_passed_once=c.tests_passed_once,
                ),
            ),
            coverage=V1BenchmarkCoverage(
                coverage=coverage_f if coverage_val is not None else None,
                coverage_line_pct=cov.coverage_line_pct if cov is not None else None,
                coverage_region_pct=cov.coverage_region_pct if cov is not None else None,
                coverage_tool=cov.coverage_tool if cov is not None else "",
                coverage_error=cov.coverage_error if cov is not None else None,
            ),
            lean=V1BenchmarkLean(
                lean_attempts=c.lean_attempts,
                lean_build_success=c.lean_build_success,
                lean_build_success_achieved=c.lean_build_success,
                lean_has_sorry=c.lean_has_sorry,
                lean_valid=lean_valid,
            ),
            scoring=V1BenchmarkScoring(
                quality=quality,
                score=score,
                quality_lean=quality_lean,
                quality_unit=quality_unit,
                quality_prop=quality_prop,
                efficiency_denominator=efficiency_denominator,
                efficiency_log_tokens_term=eff_log_tok,
                efficiency_log_time_term=eff_log_time,
            ),
            model=model,
            elapsed_seconds=c.elapsed_seconds_llm_turn,
            input_tokens=c.input_tokens,
            output_tokens=c.output_tokens,
            response_length=c.response_length,
            pipeline=V1BenchmarkPipeline(
                build_passed=c.build_passed,
                tests_passed=c.tests_passed,
                lake_passed=c.lake_passed,
                tests_subagent_ran=c.tests_subagent_ran,
                unit_tests_subagent_ran=c.unit_tests_subagent_ran,
                prop_tests_subagent_ran=c.prop_tests_subagent_ran,
                tests_present_once=c.tests_present_once,
                tests_passed_once=c.tests_passed_once,
                stages=[r.to_dict() for r in c.pipeline_record],
            ),
        )

    # ------------------------------------------------------------------
    # Convenience: calculate and save to file
    # ------------------------------------------------------------------

    @staticmethod
    async def calculate_and_save(
        *,
        workspace: Path,
        outcome_path: Path,
        benchmark_name: str = "",
        input_type: str = "",
        model: str = "",
        task_id: str = "",
        skip_coverage: bool = True,
    ) -> V1BenchmarkMetrics:
        """Load outcome, calculate common data + V1 metrics, and save to results/metrics.json.

        This is the main entry point for post-benchmark metrics generation.
        """
        from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
        from src.benchmark.pipeline import Pipeline

        outcome = BenchmarkSessionOutcome.load_from_json(outcome_path)

        # Use a real Pipeline so sorry scanning has a workspace to scan.
        # Pipeline.load needs a valid pipeline YAML; fall back gracefully.
        try:
            pipeline = Pipeline.load("rust_code_aeneas", workspace)
        except Exception:
            pipeline = Pipeline.load("mock_pipeline", workspace)

        # Re-wrap with pipeline state so sorry scanning works
        wrapped = BenchmarkSessionOutcome(
            pipeline_record=outcome.pipeline_record,
            response_text=outcome.response_text,
            session_error=outcome.session_error,
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            llm_turn_elapsed_seconds=outcome.llm_turn_elapsed_seconds,
            pipeline_state=pipeline,
        )

        common = CommonBenchmarkDataCalculator(wrapped)
        v1_calc = V1BenchmarkMetricsCalculator(common)

        coverage_info: LlvmCoverageMetrics | None = None
        if not skip_coverage:
            coverage_info = await common.calculate_coverage(workspace)

        metrics = v1_calc.calculate_metrics(
            benchmark_name=benchmark_name,
            input_type=input_type,
            model=model,
            task_id=task_id,
            coverage_info=coverage_info,
        )

        # Save to results/metrics.json
        results_dir = workspace / "results"
        results_dir.mkdir(parents=True, exist_ok=True)
        metrics_path = results_dir / "metrics.json"
        with open(metrics_path, "w", encoding="utf-8") as fh:
            import json

            json.dump(metrics.to_dict(), fh, indent=2, default=str)

        return metrics