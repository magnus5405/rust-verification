"""Scrollable batch-selector list."""

from textual.containers import VerticalScroll


class BatchSelector(VerticalScroll):
    def __init__(self) -> None:
        super().__init__(id="batch-scroll")
