"""Progress widget for the active benchmark header."""

from textual.widgets import ProgressBar


class ProgressDisplay(ProgressBar):
    def __init__(self) -> None:
        super().__init__(total=100, show_eta=False, show_percentage=False, id="mode-progress")
