"""Shared log view helpers for Textual screens."""

from __future__ import annotations

from rich.markup import escape
from textual.widgets import RichLog


class LogView(RichLog):
    """Rich log with a small convenience API for plain text lines."""

    def append_line(self, message: str) -> None:
        self.write(escape(message))

    def append_from_thread(self, message: str) -> None:
        self.app.call_from_thread(self.append_line, message)
