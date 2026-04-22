"""Benchmark mode selector widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import RadioButton, RadioSet


class ModeSelector(Horizontal):
    def compose(self) -> ComposeResult:
        with RadioSet(id="mode-radio"):
            yield RadioButton("Rust Code", value=True, id="rb-rust")
            yield RadioButton("Natural Language", id="rb-nl")
            yield RadioButton("Cargo Crate", id="rb-crate")
            yield RadioButton("Predefined Task", id="rb-predefined")
