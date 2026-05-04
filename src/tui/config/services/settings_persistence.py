"""Persistence helpers for configuration screen saves."""

from __future__ import annotations

from src.tui.models import TuiSettings
from src.tui.settings import (
    delete_provider_settings,
    save_settings,
    update_provider_settings,
    update_sdk_settings,
)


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


def save_provider_preferences(
    provider_id: str,
    *,
    provider_type: str,
    model_id: str,
    reasoning_effort: str | None,
    clear_reasoning_effort: bool = False,
    api_key: str | None,
    base_url: str | None,
    wire_api: str | None,
    bearer_token: str | None = None,
    subagent_profile_id: str | None = None,
    verification_method: str,
    selected_provider: str | None = None,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Persist one provider profile while preserving unrelated profiles."""

    updated = update_provider_settings(
        provider_id,
        provider_type=provider_type,
        model=model_id,
        reasoning_effort=reasoning_effort,
        clear_reasoning_effort=clear_reasoning_effort,
        api_key=api_key,
        base_url=base_url,
        wire_api=wire_api,
        bearer_token=bearer_token,
        subagent_profile_id=subagent_profile_id,
        verification_method=verification_method,
        selected_provider=selected_provider,
        settings=settings,
    )
    save_settings(updated)
    return updated


def delete_provider_preferences(
    provider_id: str,
    *,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Delete one provider profile from the persisted settings store."""

    updated = delete_provider_settings(provider_id, settings=settings)
    save_settings(updated)
    return updated
