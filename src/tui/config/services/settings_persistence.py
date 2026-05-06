"""Persistence helpers for configuration screen saves."""

from __future__ import annotations

from dataclasses import replace

from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    SettingsManager,
    WireApiKind,
)
from src.models.model_interface import SDKClientKind
from src.models.provider_profiles import normalize_provider_type
from src.tui.models import TuiSettings
from src.tui.settings import DEFAULT_PROVIDER_ID
from src.tui.config.services.config_loader import settings_from_model_profiles


def _provider_kind(provider_type: str | None) -> SDKProviderKind:
    normalized = normalize_provider_type(provider_type)
    if normalized == "copilot":
        return SDKProviderKind.COPILOT
    return SDKProviderKind(normalized)


def _wire_api(wire_api: str | None) -> WireApiKind | None:
    if not wire_api:
        return None
    return WireApiKind(wire_api)


def _model_configuration(
    provider_id: str,
    *,
    provider_type: str,
    model_id: str,
    reasoning_effort: str | None,
    api_key: str | None,
    base_url: str | None,
    wire_api: str | None,
) -> ModelConfiguration:
    return ModelConfiguration(
        model_name=model_id,
        provider=ProviderConfig(
            provider_id=provider_id,
            provider_kind=_provider_kind(provider_type),
            wire_api=_wire_api(wire_api),
            api_key=api_key or None,
            base_url=base_url or None,
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort=reasoning_effort,
    )


def _subagent_configuration(
    profiles_by_id: dict[str, ModelProfile],
    subagent_profile_id: str | None,
) -> ModelConfiguration | None:
    if not subagent_profile_id:
        return None
    profile = profiles_by_id.get(subagent_profile_id)
    if profile is None:
        return None
    return replace(profile.main_model)


def _save_profiles(
    profiles: list[ModelProfile],
    *,
    selected_provider: str | None = None,
    verification_method: str | None = None,
) -> TuiSettings:
    SettingsManager.save_model_profiles(profiles)
    return settings_from_model_profiles(
        profiles,
        selected_provider=selected_provider,
        verification_method=verification_method,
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
    """Persist one SDK profile through SettingsManager."""

    del settings
    provider_id = DEFAULT_PROVIDER_ID if sdk_id == "copilot" else sdk_id
    return save_provider_preferences(
        provider_id,
        provider_type="copilot" if sdk_id == "copilot" else sdk_id,
        model_id=model_id,
        reasoning_effort=reasoning_effort,
        clear_reasoning_effort=clear_reasoning_effort,
        api_key=api_key,
        base_url=None,
        wire_api=None if sdk_id == "copilot" else "completions",
        verification_method=verification_method,
        selected_provider=selected_sdk or provider_id,
    )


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
    """Persist one provider profile through SettingsManager."""

    del bearer_token, settings
    profiles = SettingsManager.load_model_profiles()
    profiles_by_id = {profile.profile_id: profile for profile in profiles}
    saved_reasoning = None if clear_reasoning_effort else reasoning_effort
    main_model = _model_configuration(
        provider_id,
        provider_type=provider_type,
        model_id=model_id,
        reasoning_effort=saved_reasoning,
        api_key=api_key,
        base_url=base_url,
        wire_api=wire_api,
    )
    updated_profile = ModelProfile(
        profile_id=provider_id,
        main_model=main_model,
        subagent_model=_subagent_configuration(profiles_by_id, subagent_profile_id),
    )
    updated_profiles = [
        updated_profile if profile.profile_id == provider_id else profile for profile in profiles
    ]
    if provider_id not in profiles_by_id:
        updated_profiles.append(updated_profile)

    return _save_profiles(
        updated_profiles,
        selected_provider=selected_provider or provider_id,
        verification_method=verification_method,
    )


def delete_provider_preferences(
    provider_id: str,
    *,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Delete one provider profile through SettingsManager."""

    del settings
    profiles = SettingsManager.load_model_profiles()
    if len(profiles) <= 1:
        return settings_from_model_profiles(profiles, selected_provider=provider_id)

    updated_profiles = [profile for profile in profiles if profile.profile_id != provider_id]
    selected = updated_profiles[0].profile_id if updated_profiles else DEFAULT_PROVIDER_ID
    return _save_profiles(updated_profiles, selected_provider=selected)
