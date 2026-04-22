"""Action helpers for the report TUI."""

from __future__ import annotations

from pathlib import Path

from textual.widgets import Checkbox


def parse_filters(raw: str) -> list[str] | None:
    values = [item.strip() for item in raw.split(",") if item.strip()]
    return values or None


def selected_input_paths(app: "ReportApp") -> list[Path]:
    """Resolve selected batch folders from the current UI state."""

    if app.query_one("#use-all", Checkbox).value:
        return [app.benchmarks_root]

    inputs: list[Path] = []
    for checkbox in app.query(Checkbox):
        checkbox_id = checkbox.id or ""
        if checkbox_id == "use-all" or checkbox_id not in app.state.batch_paths:
            continue
        if checkbox.value:
            inputs.append(app.state.batch_paths[checkbox_id])
    return inputs


from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from src.tui.report.screen import ReportApp
