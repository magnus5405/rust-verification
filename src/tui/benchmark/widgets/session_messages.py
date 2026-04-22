"""Helpers for creating benchmark transcript message widgets."""

from rich.markdown import Markdown as RichMarkdown
from textual.widgets import Static


def session_message(content: str, css_class: str) -> Static:
    if css_class == "assistant-msg":
        return Static(RichMarkdown(content), classes=css_class)
    return Static(content, classes=css_class)


def assistant_message(content: str) -> Static:
    return Static(RichMarkdown(content), classes="assistant-msg")
