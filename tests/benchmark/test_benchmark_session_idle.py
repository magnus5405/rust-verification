"""Tests for benchmark session idle / turn completion helpers."""

import asyncio
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from copilot.generated.session_events import SessionEventType

from src.benchmark.orchestration.benchmark_session import (
    send_prompt_and_wait_benchmark_turn,
    session_idle_benchmark_turn_complete,
)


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


class _ScriptedSession:
    """Minimal SDK session double for benchmark-turn re-prompt tests.

    Each entry in ``script`` is a list of events to dispatch in response to the
    corresponding ``send`` call. After each send, the recorded handlers receive
    every event in that list (in order) before ``send`` returns.
    """

    def __init__(self, script: list[list[SimpleNamespace]]) -> None:
        self._script = list(script)
        self._handlers: list[Callable[[Any], None]] = []
        self.sends: list[dict[str, Any]] = []

    def on(self, handler: Callable[[Any], None]) -> Callable[[], None]:
        self._handlers.append(handler)

        def _unsubscribe() -> None:
            if handler in self._handlers:
                self._handlers.remove(handler)

        return _unsubscribe

    async def send(self, options: dict[str, Any]) -> None:
        self.sends.append(options)
        if not self._script:
            return
        events = self._script.pop(0)
        for ev in events:
            await asyncio.sleep(0)
            for handler in list(self._handlers):
                handler(ev)


def _idle_event() -> SimpleNamespace:
    return SimpleNamespace(
        type=SessionEventType.SESSION_IDLE,
        data=SimpleNamespace(background_tasks=None),
    )


def _denial_event(tool_name: str, feedback: str) -> SimpleNamespace:
    return SimpleNamespace(
        type=SessionEventType.PERMISSION_COMPLETED,
        data=SimpleNamespace(
            request_id="perm_1",
            tool_call_id="call_1",
            tool_name=tool_name,
            result=SimpleNamespace(
                kind="denied-by-rules",
                feedback=feedback,
                message="Tool not allowed in current stage.",
                rules=[],
                path="/",
            ),
        ),
    )


def test_send_prompt_re_prompts_on_permission_denial() -> None:
    session = _ScriptedSession(
        script=[
            [_denial_event("cargo_test", "Denied 'cargo_test' for stage 'test_writing'."), _idle_event()],
            [_idle_event()],
        ]
    )

    asyncio.run(
        send_prompt_and_wait_benchmark_turn(
            session, {"prompt": "Begin the pipeline.", "timeout": 5.0}
        )
    )

    assert len(session.sends) == 2, "expected an initial send plus a denial continuation send"
    assert session.sends[0]["prompt"] == "Begin the pipeline."
    continuation = session.sends[1]["prompt"]
    assert "cargo_test" in continuation
    assert "denied" in continuation.lower()
    assert "advance_to_next_task" in continuation


def test_send_prompt_does_not_re_prompt_without_denial() -> None:
    session = _ScriptedSession(script=[[_idle_event()]])

    asyncio.run(
        send_prompt_and_wait_benchmark_turn(
            session, {"prompt": "Begin the pipeline.", "timeout": 5.0}
        )
    )

    assert len(session.sends) == 1


def test_send_prompt_caps_denial_continuations() -> None:
    # Every send produces a fresh denial (unique tool_call_id, so dedup doesn't
    # filter it) so the cap is the only thing that can stop the loop.
    def _denial_with_id(idx: int) -> SimpleNamespace:
        return SimpleNamespace(
            type=SessionEventType.PERMISSION_COMPLETED,
            data=SimpleNamespace(
                request_id=f"perm_{idx}",
                tool_call_id=f"call_{idx}",
                tool_name="cargo_test",
                result=SimpleNamespace(
                    kind="denied-by-rules",
                    feedback="denied",
                    message="denied",
                    rules=[],
                    path="/",
                ),
            ),
        )

    session = _ScriptedSession(
        script=[
            [_denial_with_id(i), _idle_event()]
            for i in range(10)
        ]
    )

    asyncio.run(
        send_prompt_and_wait_benchmark_turn(
            session, {"prompt": "Begin.", "timeout": 5.0}
        )
    )

    # Initial send + 3 continuations (the cap) = 4 sends.
    assert len(session.sends) == 4


def _tool_complete_event(tool_call_id: str, tool_name: str) -> SimpleNamespace:
    """Successful (non-denied) TOOL_EXECUTION_COMPLETE event."""

    return SimpleNamespace(
        type=SessionEventType.TOOL_EXECUTION_COMPLETE,
        data=SimpleNamespace(
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            result=SimpleNamespace(kind="success", content=""),
        ),
    )


def test_send_prompt_resets_denial_counter_after_progress() -> None:
    """Successful tool calls between denials should reset the consecutive cap.

    A benchmark turn that legitimately needs the agent to call
    advance_to_next_task at several stages will accumulate one denial per stage.
    As long as a successful tool runs in between (e.g. advance_to_next_task
    itself), the cap should not trip.
    """

    def _denial(idx: int, tool: str) -> SimpleNamespace:
        return SimpleNamespace(
            type=SessionEventType.PERMISSION_COMPLETED,
            data=SimpleNamespace(
                request_id=f"perm_{idx}",
                tool_call_id=f"denied_call_{idx}",
                tool_name=tool,
                result=SimpleNamespace(
                    kind="denied-by-rules",
                    feedback="denied",
                    message="denied",
                    rules=[],
                    path="/",
                ),
            ),
        )

    # 5 consecutive denial-then-progress cycles. Without the reset this would
    # exceed the 3-continuation cap; with the reset every cycle resets the
    # counter back to 1 because progress was made each time.
    cycles = 5
    script: list[list[SimpleNamespace]] = [[_denial(0, "cargo_test"), _idle_event()]]
    for i in range(1, cycles):
        script.append(
            [
                _tool_complete_event(f"ok_call_{i}", "advance_to_next_task"),
                _denial(i, "cargo_build"),
                _idle_event(),
            ]
        )
    script.append([_tool_complete_event("ok_final", "cargo_test"), _idle_event()])

    session = _ScriptedSession(script=script)

    asyncio.run(
        send_prompt_and_wait_benchmark_turn(
            session, {"prompt": "Begin.", "timeout": 5.0}
        )
    )

    # Initial send + one continuation per denial cycle = 1 + 5 = 6 sends.
    # If the cap weren't resetting on progress we'd stop at 4.
    assert len(session.sends) == cycles + 1
