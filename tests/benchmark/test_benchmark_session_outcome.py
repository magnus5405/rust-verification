from __future__ import annotations

from pathlib import Path

from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.pipeline import PipelineRecordOutcome


def _make_record() -> PipelineRecordOutcome:
    return PipelineRecordOutcome(
        stage="verify",
        tool_name="cargo_build",
        exit_code=0,
        goal="write_file",
        advanced=True,
        next_stage="summarise",
        reason="goal_completed_advanced",
        duration_seconds=1.25,
        timestamp_milliseconds=123456,
    )


def test_benchmark_session_outcome_round_trip(tmp_path: Path) -> None:
    outcome = BenchmarkSessionOutcome(
        pipeline_record=[_make_record()],
        response_text="ok",
        session_error=None,
        input_tokens=10,
        output_tokens=20,
        llm_turn_elapsed_seconds=0.75,
    )

    path = tmp_path / "outcome.json"
    outcome.save_as_json(path)
    loaded = BenchmarkSessionOutcome.load_from_json(path)

    assert loaded.pipeline_record == outcome.pipeline_record
    assert loaded.response_text == outcome.response_text
    assert loaded.session_error == outcome.session_error
    assert loaded.input_tokens == outcome.input_tokens
    assert loaded.output_tokens == outcome.output_tokens
    assert loaded.llm_turn_elapsed_seconds == outcome.llm_turn_elapsed_seconds
