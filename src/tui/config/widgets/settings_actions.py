"""Action controls for the configuration screen."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Static


class SettingsActions(Horizontal):
    def compose(self) -> ComposeResult:
        yield Button("Save Config", id="save-btn", variant="primary", disabled=True)
        yield Static(
            "[dim]Save configuration, then start chatting to validate model and connection.[/dim]",
            id="save-hint",
        )
