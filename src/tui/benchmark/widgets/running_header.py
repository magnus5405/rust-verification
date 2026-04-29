"""Running benchmark header widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

from src.tui.benchmark.widgets.progress_display import ProgressDisplay


class RunningHeader(Horizontal):
    def compose(self) -> ComposeResult:
        with Horizontal(id="title-wrap"):
            yield Static("", id="running-title")
        with Horizontal(id="progress-wrap"):
            yield ProgressDisplay()
            yield Static("Context: -- / --", id="context-usage")
        yield Static("0% · 00:00", id="run-meta")
