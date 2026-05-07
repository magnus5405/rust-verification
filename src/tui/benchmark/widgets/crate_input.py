"""Cargo crate input helpers."""

from textual.widgets import TextArea


def configure_crate_input(text_area: TextArea) -> None:
    text_area.language = "markdown"
    text_area.placeholder = "Optional custom crate path containing Cargo.toml"
    text_area.display = True
    text_area.disabled = False
