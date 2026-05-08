"""Benchmark name input widget."""

from textual.widgets import Input


class BenchmarkNameInput(Input):
    def __init__(self) -> None:
        super().__init__(
            placeholder="benchmark-name",
            id="bench-name",
            tooltip="Benchmark name",
        )
