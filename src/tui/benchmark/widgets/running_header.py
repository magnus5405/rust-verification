"""Running benchmark header widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

from src.tui.benchmark.widgets.progress_display import ProgressDisplay


class RunningHeader(Horizontal):
    def compose(self) -> ComposeResult:
        yield Static("", id="running-title")
        with Horizontal(id="running-progress"):
            yield ProgressDisplay()
            yield Static("0% ⋅ Stage 0/0", id="progress-meta")
        yield Static("Context: --/--", id="context-usage")
        yield Static("", id="running-spacer")
