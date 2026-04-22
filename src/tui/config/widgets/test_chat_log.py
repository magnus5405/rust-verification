"""Test chat log widget."""

from textual.containers import VerticalScroll


class TestChatLog(VerticalScroll):
    def __init__(self) -> None:
        super().__init__(id="chat-container")
