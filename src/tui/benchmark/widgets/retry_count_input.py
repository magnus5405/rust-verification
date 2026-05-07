"""Benchmark retry-count input widget."""

from textual.validation import Integer
from textual.widgets import Input


class RetryCountInput(Input):
    def __init__(self) -> None:
        super().__init__(
            value="1",
            placeholder="retries",
            restrict=r"\d*",
            max_length=3,
            validators=Integer(minimum=0),
            validate_on=["changed"],
            id="retry-count",
            tooltip="Retries per benchmark step",
        )
