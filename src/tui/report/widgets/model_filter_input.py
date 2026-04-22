"""Model-filter input widget."""

from textual.widgets import Input


class ModelFilterInput(Input):
    def __init__(self) -> None:
        super().__init__(
            placeholder="filter substring or slug (comma-separated list)",
            id="models-filter",
            classes="form-input",
        )
