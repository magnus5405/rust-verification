"""Task-filter input widget."""

from textual.widgets import Input


class TaskFilterInput(Input):
    def __init__(self) -> None:
        super().__init__(
            placeholder="e.g. division_for_loop,square (comma-separated list)",
            id="tasks-filter",
            classes="form-input",
        )
