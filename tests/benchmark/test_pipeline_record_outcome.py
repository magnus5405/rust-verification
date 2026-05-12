from __future__ import annotations

import pytest

from src.benchmark.pipeline import PipelineRecordOutcome


def _make_outcome(*, advanced: bool, goal: str) -> PipelineRecordOutcome:
    return PipelineRecordOutcome(
        stage="verify",
        tool_name="cargo_build",
        exit_code=0,
        goal=goal,
        advanced=advanced,
        next_stage="summarise",
        reason="goal_completed_advanced" if advanced else "no_goal_configured",
        duration_seconds=0.5,
        timestamp_milliseconds=123456,
    )


def test_pipeline_record_outcome_round_trip_with_goal() -> None:
    outcome = _make_outcome(advanced=True, goal="write_file")

    round_tripped = PipelineRecordOutcome.from_dict(outcome.to_dict())

    assert round_tripped == outcome


def test_pipeline_record_outcome_round_trip_with_empty_goal() -> None:
    outcome = _make_outcome(advanced=False, goal="")

    round_tripped = PipelineRecordOutcome.from_dict(outcome.to_dict())

    assert round_tripped == outcome
