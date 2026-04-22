"""Credential form for the configuration TUI."""

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Input, Label


class SdkCredentialsForm(Vertical):
    """Small credential section that adapts labels by active SDK."""

    def compose(self) -> ComposeResult:
        yield Label("GitHub Copilot token", id="sdk-api-key-label")
        yield Input(
            placeholder="Paste token or leave blank to use .env fallback",
            password=True,
            id="sdk-api-key",
        )
