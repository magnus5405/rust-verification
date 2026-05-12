from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome


@dataclass(slots=True)
class BenchmarkViewEvent:
    kind: str
    message: str = ""
    payload: dict[str, Any] | None = None


class BenchmarkView:
    is_active: bool
    _benchmark_log: list[str]

    def __init__(
        self,
        *,
        workspace: Path | None = None,
        on_end: Callable[[], Any] | None = None,
    ) -> None:
        self.is_active = True
        self._benchmark_log = []
        self.workspace = workspace
        self._outcome: Optional[BenchmarkSessionOutcome] = None
        self.session_error: str | None = None
        self.completed = False
        self._task: asyncio.Task[Any] | None = None
        self._on_end = on_end
        self._subscribers: list[Callable[[BenchmarkViewEvent], None]] = []
        self._done_event = asyncio.Event()

    def is_benchmark_active(self) -> bool:
        return self.is_active

    def view_benchmark_log(self) -> list[str]:
        return self._benchmark_log

    def get_benchmark_log_length(self) -> int:
        return len(self._benchmark_log)

    def get_benchmark_entry(self, index: int) -> str:
        return self._benchmark_log[index]

    def add_log_entry(self, entry: str) -> None:
        self._benchmark_log.append(entry)
        self.publish("log", entry)

    def get_benchmark_outcome(self) -> BenchmarkSessionOutcome:
        if self._outcome is None:
            raise ValueError("Benchmark outcome not set yet.")
        return self._outcome
    
    def set_benchmark_outcome(self, outcome: BenchmarkSessionOutcome) -> None:
        self._outcome = outcome

    def publish(
        self,
        kind: str,
        message: str = "",
        payload: dict[str, Any] | None = None,
    ) -> None:
        event = BenchmarkViewEvent(kind=kind, message=message, payload=payload)
        for subscriber in list(self._subscribers):
            subscriber(event)

    def subscribe(self, subscriber: Callable[[BenchmarkViewEvent], None]) -> Callable[[], None]:
        self._subscribers.append(subscriber)

        def _unsubscribe() -> None:
            try:
                self._subscribers.remove(subscriber)
            except ValueError:
                return

        return _unsubscribe

    def bind_task(self, task: asyncio.Task[Any]) -> None:
        self._task = task

        def _done(completed_task: asyncio.Task[Any]) -> None:
            if completed_task.cancelled():
                self.session_error = self.session_error or "Benchmark cancelled"
            elif completed_task.exception() is not None:
                self.session_error = str(completed_task.exception())
            self.completed = True
            self.is_active = False
            self._done_event.set()

        task.add_done_callback(_done)

    async def wait(self) -> Any | None:
        if self._task is not None:
            try:
                self.outcome = await self._task
            finally:
                self.completed = True
                self.is_active = False
                self._done_event.set()
            return self.outcome
        await self._done_event.wait()
        return self.outcome

    # This function is exposed to the caller that calls BenchmarkController.
    # It allows the caller to signal that the benchmark should be aborted.
    # For example, this could be used when clicking the "End Session" button in the TUI.
    def end_benchmark(self) -> None:
        self.is_active = False
        if self._on_end is not None:
            result = self._on_end()
            if asyncio.iscoroutine(result):
                asyncio.create_task(result)
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self.publish("ended", "Benchmark ended")
