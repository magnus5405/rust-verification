"""Rust input helpers."""

from textual.widgets import TextArea


def build_rust_input() -> TextArea:
    text_area = TextArea(
        id="input-area",
        language="rust",
        theme="monokai",
        show_line_numbers=True,
        soft_wrap=True,
    )
    text_area.placeholder = "Paste Rust code for src/lib.rs"
    return text_area


def configure_rust_input(text_area: TextArea) -> None:
    text_area.language = "rust"
    text_area.placeholder = "Paste Rust code for src/lib.rs"
    text_area.display = True
    text_area.disabled = False
