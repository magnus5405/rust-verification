"""Small shared UI helpers."""

from __future__ import annotations

from collections.abc import Iterable

from textual.widget import Widget


def set_disabled(widgets: Iterable[Widget], disabled: bool) -> None:
    """Apply one disabled value across multiple widgets."""

    for widget in widgets:
        widget.disabled = disabled
