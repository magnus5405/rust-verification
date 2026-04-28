"""Action controls for the configuration screen."""

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Static


class SettingsActions(Vertical):
    def compose(self) -> ComposeResult:
        with Horizontal(id="actions-buttons-row"):
            yield Button("Save Profile", id="save-btn", variant="primary", disabled=True)
            yield Button("Delete Profile", id="delete-provider-btn", variant="error", disabled=True)
        yield Static(
            "[dim]Save profile, then start chatting to validate model and connection.[/dim]",
            id="save-hint",
        )
