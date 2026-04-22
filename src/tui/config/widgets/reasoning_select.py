"""Reasoning-effort selector widget."""

from textual.widgets import Select


class ReasoningSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__([], prompt="N/A", id="reasoning-select", disabled=True)
