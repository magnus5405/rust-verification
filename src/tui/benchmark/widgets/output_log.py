"""Primary benchmark/session output log container."""

from textual.containers import VerticalScroll


class OutputLog(VerticalScroll):
    def __init__(self) -> None:
        super().__init__(id="output-container")
