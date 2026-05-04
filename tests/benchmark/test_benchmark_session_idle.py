"""Tests for benchmark session idle / turn completion helpers."""

from types import SimpleNamespace

import pytest
from copilot.generated.session_events import SessionEventType

from src.benchmark.orchestration.benchmark_session import session_idle_benchmark_turn_complete


@pytest.mark.parametrize(
    ("etype", "data", "expected"),
    [
        (SessionEventType.ASSISTANT_MESSAGE, SimpleNamespace(), False),
        (
            SessionEventType.SESSION_IDLE,
            SimpleNamespace(background_tasks=None),
            True,
        ),
        (
            SessionEventType.SESSION_IDLE,
            SimpleNamespace(
                background_tasks=SimpleNamespace(agents=[], shells=[])
            ),
            True,
        ),
        (
            SessionEventType.SESSION_IDLE,
            SimpleNamespace(
                background_tasks=SimpleNamespace(
                    agents=[SimpleNamespace(agent_id="a", agent_type="t")],
                    shells=[],
                )
            ),
            False,
        ),
        (
            SessionEventType.SESSION_IDLE,
            SimpleNamespace(
                background_tasks=SimpleNamespace(
                    agents=[],
                    shells=[SimpleNamespace(shell_id="s")],
                )
            ),
            False,
        ),
    ],
)
def test_session_idle_benchmark_turn_complete(
    etype: SessionEventType,
    data: object,
    expected: bool,
) -> None:
    ev = SimpleNamespace(type=etype, data=data)
    assert session_idle_benchmark_turn_complete(ev) is expected
