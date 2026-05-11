"""Running benchmark header widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

from src.tui.benchmark.widgets.progress_display import ProgressDisplay


class RunningHeader(Horizontal):
    """Title + bar + stage text are separate grid cells so the label is not clipped.

    Nesting ``Static`` next to ``ProgressBar`` inside a :class:`~textual.containers.Horizontal`
    hides the label when the bar is wide, because Horizontal defaults to ``overflow: hidden``.
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="running-title")
        yield ProgressDisplay()
        yield Static("0% ⋅ Stage 0/0", id="progress-meta")
        yield Static("Context: --/--", id="context-usage")
        yield Static("", id="running-spacer")
