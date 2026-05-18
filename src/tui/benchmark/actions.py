"""Small action helpers for the benchmark screen."""

from __future__ import annotations

from textual.widgets import Select, TextArea

from src.tui.benchmark.widgets.crate_input import configure_crate_input
from src.tui.benchmark.widgets.nl_input import configure_nl_input
from src.tui.benchmark.widgets.rust_input import configure_rust_input


def apply_input_mode(app: "BenchmarkApp", button_id: str) -> None:
    """Switch the benchmark input mode and update the shared text area."""

    text_area = app.query_one("#input-area", TextArea)
    predefined_select = app.query_one("#predefined-select", Select)

    if button_id == "rb-rust":
        app.state.input_mode = "rust_code"
        predefined_select.display = False
        predefined_select.disabled = True
        configure_rust_input(text_area)
    elif button_id == "rb-nl":
        app.state.input_mode = "natural_language"
        predefined_select.display = False
        predefined_select.disabled = True
        configure_nl_input(text_area)
    elif button_id == "rb-crate":
        app.state.input_mode = "cargo_crate"
        predefined_select.display = True
        predefined_select.disabled = False
        configure_crate_input(text_area)
    elif button_id == "rb-predefined":
        app.state.input_mode = "predefined_task"
        predefined_select.display = True
        predefined_select.disabled = False
        text_area.display = False
        text_area.disabled = True


from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from src.tui.benchmark.screen import BenchmarkApp
