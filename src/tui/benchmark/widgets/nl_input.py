"""Natural-language input helpers."""

from textual.widgets import TextArea


def configure_nl_input(text_area: TextArea) -> None:
    text_area.language = "markdown"
    text_area.display = True
    text_area.disabled = False
