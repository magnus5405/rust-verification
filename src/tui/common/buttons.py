"""Shared helpers for action buttons."""

from __future__ import annotations

from textual.widgets import Button


def set_button_busy(button: Button, *, busy: bool, idle_label: str, busy_label: str) -> None:
    """Flip a button between idle and busy states."""

    button.disabled = busy
    button.label = busy_label if busy else idle_label
