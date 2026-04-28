"""Action helpers for the configuration screen."""

from __future__ import annotations

from textual.widgets import Input, Select


def update_reasoning_widget(app: "SDKConfiguration") -> None:
    """Refresh reasoning options based on the selected model."""

    reasoning_select = app.query_one("#reasoning-select", Select)
    model = app.state.selected_model
    if model and model.supported_reasoning_efforts:
        efforts = list(model.supported_reasoning_efforts)
        reasoning_select.set_options([(effort, effort) for effort in efforts])
        reasoning_select.disabled = False
        saved = app.state.resolved_settings.providers.get(
            app.state.selected_sdk
        ) or app.state.resolved_settings.sdks.get(app.state.selected_sdk)
        if saved and saved.reasoning_effort in efforts:
            reasoning_select.value = saved.reasoning_effort
            app.state.selected_reasoning = saved.reasoning_effort
        elif model.default_reasoning_effort and model.default_reasoning_effort in efforts:
            reasoning_select.value = model.default_reasoning_effort
            app.state.selected_reasoning = model.default_reasoning_effort
        return

    reasoning_select.set_options([])
    reasoning_select.disabled = True
    app.state.selected_reasoning = None


def current_api_key(app: "SDKConfiguration") -> str:
    """Read the currently visible API key field."""

    return app.query_one("#sdk-api-key", Input).value.strip()


from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from src.tui.config.screen import SDKConfiguration
