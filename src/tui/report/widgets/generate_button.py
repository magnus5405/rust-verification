"""Generate button widget."""

from textual.widgets import Button


class GenerateButton(Button):
    def __init__(self) -> None:
        super().__init__("Generate report", variant="primary", id="generate", disabled=True)
