"""Benchmark turn-type selector widget."""

from textual.widgets import Select


class TurnTypeSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__(
            [("Continuous", "continuous"), ("Sequential", "sequential")],
            prompt="Type",
            id="turn-type-select",
            value="continuous",
            allow_blank=False,
            tooltip="Benchmark mode",
        )
