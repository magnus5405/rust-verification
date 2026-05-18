"""Rust input helpers."""

from textual.widgets import TextArea


def build_rust_input() -> TextArea:
    return TextArea(
        id="input-area",
        language="rust",
        theme="monokai",
        show_line_numbers=True,
        soft_wrap=True,
        tooltip="Benchmark task",
    )


def configure_rust_input(text_area: TextArea) -> None:
    text_area.language = "rust"
    text_area.display = True
    text_area.disabled = False
