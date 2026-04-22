"""Output directory input widget."""

from textual.widgets import Input


class OutputDirInput(Input):
    def __init__(self, default_value: str) -> None:
        super().__init__(default_value, id="output-dir", classes="form-input")
