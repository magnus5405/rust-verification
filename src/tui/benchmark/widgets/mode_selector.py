"""Benchmark mode selector widgets."""

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import RadioButton, RadioSet


class ModeSelector(Horizontal):
    def compose(self) -> ComposeResult:
        with RadioSet(id="mode-radio"):
            rust_code = RadioButton("Rust Code", value=True, id="rb-rust")
            rust_code.tooltip = "Benchmark type"
            yield rust_code

            natural_language = RadioButton("Natural Language", id="rb-nl")
            natural_language.tooltip = "Benchmark type"
            yield natural_language

            cargo_crate = RadioButton("Cargo Crate", id="rb-crate")
            cargo_crate.tooltip = "Benchmark type"
            yield cargo_crate

            predefined_task = RadioButton("Predefined Task", id="rb-predefined")
            predefined_task.tooltip = "Benchmark type"
            yield predefined_task
