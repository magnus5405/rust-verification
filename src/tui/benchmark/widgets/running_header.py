"""Running benchmark header widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

from src.tui.benchmark.widgets.progress_display import ProgressDisplay


class RunningHeader(Horizontal):
    def compose(self) -> ComposeResult:
        yield Static("", id="running-title")
        yield ProgressDisplay()
        yield Static("0% ⋅ Stage 0/0", id="progress-meta")
        yield Static("Context: -- / --", id="context-usage")
        yield Static("00:00", id="run-meta")
