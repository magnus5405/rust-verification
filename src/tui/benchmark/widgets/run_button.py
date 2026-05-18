"""Run/end button widget."""

from textual.widgets import Button


class RunButton(Button):
    def __init__(self) -> None:
        super().__init__(
            "▶ Run",
            id="run-btn",
            variant="success",
            tooltip="Start benchmark",
        )
