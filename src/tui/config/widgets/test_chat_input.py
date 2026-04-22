"""Test chat input widget."""

from textual.widgets import Input


class TestChatInput(Input):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Type a message and press Enter...",
            id="chat-input",
            disabled=True,
        )
