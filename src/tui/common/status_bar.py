"""Shared status bar widget."""

from __future__ import annotations

from textual.widgets import Static


class StatusBar(Static):
    """Simple screen-level status widget."""

    DEFAULT_CSS = """
    StatusBar {
        width: 1fr;
        height: auto;
        padding: 0 2;
        background: $surface;
    }
    """

    def __init__(self, text: str = "Starting...", *, id: str = "status-bar") -> None:
        super().__init__(text, id=id)
