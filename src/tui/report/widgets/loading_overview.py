"""Top-level report loading overview text."""

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static


class LoadingOverview(Vertical):
    def compose(self) -> ComposeResult:
        yield Static(
            "[b]Comparison report[/b] — loads metrics.json / aggregate.json under benchmarks/.",
            id="header-line-a",
        )
        yield Static(
            "Or select batch folders (task/model directories with aggregate.json):",
            id="header-line-b",
        )
