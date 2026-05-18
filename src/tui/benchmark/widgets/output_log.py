"""Primary benchmark/session output log container."""

from textual.containers import VerticalScroll
from typing import Any


class OutputLog(VerticalScroll):
    can_focus = True

    def __init__(self) -> None:
        super().__init__(id="output-container")
        self._stick_to_bottom = True
        self._programmatic_scroll = False

    def on_scroll(self, event: Any) -> None:
        if self._programmatic_scroll:
            return
        self._stick_to_bottom = self.scroll_y >= self.max_scroll_y

    def reset_scroll_state(self) -> None:
        self._stick_to_bottom = True

    def scroll_end_if_needed(self) -> None:
        if not self._stick_to_bottom:
            return
        self._programmatic_scroll = True
        try:
            self.scroll_end(animate=False)
        finally:
            self._programmatic_scroll = False
