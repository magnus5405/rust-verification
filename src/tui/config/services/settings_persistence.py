"""Persistence helpers for configuration screen saves."""

from __future__ import annotations

from src.tui.models import TuiSettings
from src.tui.settings import save_settings, update_sdk_settings


def save_sdk_preferences(
    sdk_id: str,
    *,
    model_id: str,
    reasoning_effort: str | None,
    clear_reasoning_effort: bool = False,
    api_key: str | None,
    verification_method: str,
    selected_sdk: str | None = None,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Persist one SDK's preferences while preserving other stored SDKs."""

    updated = update_sdk_settings(
        sdk_id,
        model=model_id,
        reasoning_effort=reasoning_effort,
        clear_reasoning_effort=clear_reasoning_effort,
        api_key=api_key,
        verification_method=verification_method,
        selected_sdk=selected_sdk,
        settings=settings,
    )
    save_settings(updated)
    return updated
