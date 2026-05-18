"""Predefined benchmark task selector widget."""

from textual.widgets import Select


class PredefinedTaskSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__(
            [],
            prompt="Select predefined task…",
            id="predefined-select",
            disabled=True,
            tooltip="Benchmark task",
        )
