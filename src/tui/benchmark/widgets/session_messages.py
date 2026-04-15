"""Helpers for creating benchmark transcript message widgets."""

from textual.widgets import Static


def session_message(content: str, css_class: str) -> Static:
    return Static(content, classes=css_class)

