"""Follow-up input row for active benchmark sessions."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Input


class FollowupInput(Horizontal):
    def compose(self) -> ComposeResult:
        yield Input(
            placeholder="Send a follow-up message",
            id="followup-input",
        )
        yield Button("Send", id="followup-send-btn", variant="primary")
