"""Shared boot/loading overlay widget."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Container, Vertical
from textual.widgets import Label, LoadingIndicator


class BootOverlay(Container):
    """Full-screen loading overlay shared by multiple screens."""

    DEFAULT_CSS = """
    BootOverlay {
        position: absolute;
        width: 100%;
        height: 100%;
        align: center middle;
        background: $background;
    }
    BootOverlay > Vertical {
        width: auto;
        height: auto;
        min-width: 40;
        padding: 1 2;
        border: round $primary;
        background: $panel;
        layout: vertical;
        align-horizontal: center;
    }
    BootOverlay LoadingIndicator {
        width: 100%;
        height: 3;
        content-align: center middle;
        text-align: center;
    }
    BootOverlay Label {
        margin-top: 1;
        text-align: center;
        content-align: center middle;
        color: ansi_bright_white;
        text-style: bold;
    }
    """

    def __init__(self, message: str, *, id: str = "boot-overlay") -> None:
        super().__init__(id=id)
        self._message = message

    def compose(self) -> ComposeResult:
        with Vertical(id="boot-card"):
            yield LoadingIndicator()
            yield Label(self._message, id="boot-message")

    def set_message(self, message: str) -> None:
        self._message = message
        try:
            self.query_one("#boot-message", Label).update(message)
        except Exception:
            return

    def hide(self) -> None:
        self.display = False
