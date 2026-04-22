"""SDK selector widget."""

from textual.widgets import Select


class SdkSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__([], prompt="Select SDK", id="sdk-select", disabled=True)
