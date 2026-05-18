"""Test chat input widget."""

from typing import Any, cast

from textual.events import Key
from textual.widgets import Input


class TestChatInput(Input):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Type a message and press Enter...",
            id="chat-input",
            disabled=True,
        )

    def on_key(self, event: Key) -> None:
        screen = cast(Any, self.screen)
        if event.key == "ctrl+q":
            event.stop()
            self.screen.run_worker(screen.action_quit())
        elif event.key == "ctrl+s":
            event.stop()
            screen.action_save_profile()
        elif event.key == "ctrl+delete":
            event.stop()
            screen.action_delete_profile()
