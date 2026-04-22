"""Model selector widget."""

from textual.widgets import Select


class ModelSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__([], prompt="Select model", id="model-select", disabled=True)
