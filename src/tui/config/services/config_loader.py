"""Load configuration settings for the Textual config screen."""

# mypy: ignore-errors

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    SettingsManager,
    WireApiKind,
)
from src.models.provider_profiles import normalize_provider_type
from src.tui.models import ProviderSettings, ResolvedAppConfig, TuiSettings
from src.tui.settings import (
    DEFAULT_PROVIDER_ID,
    flatten_settings,
    load_legacy_settings,
    load_user_preferences,
    resolve_runtime_settings,
)
from src.utils.client_id import SDKClientKind


def _wire_api_value(configuration: ModelConfiguration) -> str:
    wire_api = configuration.provider.wire_api
    return wire_api.value if wire_api is not None else ""


def _provider_type_value(configuration: ModelConfiguration) -> str:
    return normalize_provider_type(configuration.provider.provider_kind.value)


def _provider_kind(provider_type: str | None) -> SDKProviderKind:
    normalized = normalize_provider_type(provider_type)
    if normalized == "copilot":
        return SDKProviderKind.COPILOT
    return SDKProviderKind(normalized)


def _wire_api(wire_api: str | None, provider_type: str) -> WireApiKind | None:
    if wire_api:
        return WireApiKind(wire_api)
    if normalize_provider_type(provider_type) == "openai-compatible":
        return WireApiKind.COMPLETIONS
    return None


def _configuration_matches(left: ModelConfiguration, right: ModelConfiguration) -> bool:
    left_provider = left.provider
    right_provider = right.provider
    return (
        left.model_name == right.model_name
        and left.client_id == right.client_id
        and left.reasoning_effort == right.reasoning_effort
        and left_provider.provider_id == right_provider.provider_id
        and left_provider.provider_kind == right_provider.provider_kind
        and left_provider.wire_api == right_provider.wire_api
        and left_provider.api_key == right_provider.api_key
        and left_provider.base_url == right_provider.base_url
    )


def _subagent_profile_id(
    profile: ModelProfile,
    profiles_by_id: dict[str, ModelProfile],
) -> str | None:
    subagent = profile.subagent_model
    if subagent is None:
        return None

    provider_id = subagent.provider.provider_id
    if provider_id in profiles_by_id:
        return provider_id

    for candidate_id, candidate in profiles_by_id.items():
        if _configuration_matches(subagent, candidate.main_model):
            return candidate_id
    return None


def _legacy_provider_settings(settings: TuiSettings) -> dict[str, ProviderSettings]:
    providers = dict(settings.providers)
    copilot_sdk = settings.sdks.get("copilot")
    default_provider = providers.get(DEFAULT_PROVIDER_ID)
    if (
        copilot_sdk is not None
        and copilot_sdk.model
        and (default_provider is None or not default_provider.model)
    ):
        providers[DEFAULT_PROVIDER_ID] = ProviderSettings(
            type="copilot",
            enabled=True,
            api_key=copilot_sdk.api_key,
            model=copilot_sdk.model,
            reasoning_effort=copilot_sdk.reasoning_effort,
        )
    return providers


def _model_configuration_from_provider(
    provider_id: str,
    provider: ProviderSettings,
) -> ModelConfiguration | None:
    if not provider.model:
        return None
    provider_type = provider.type or (
        "copilot" if provider_id == DEFAULT_PROVIDER_ID else provider_id
    )
    try:
        provider_kind = _provider_kind(provider_type)
        wire_api = _wire_api(provider.wire_api, provider_type)
    except ValueError:
        return None
    return ModelConfiguration(
        model_name=provider.model,
        provider=ProviderConfig(
            provider_id=provider_id,
            provider_kind=provider_kind,
            wire_api=wire_api,
            api_key=provider.api_key or None,
            base_url=provider.base_url or None,
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort=provider.reasoning_effort or None,
    )


def _model_profiles_from_legacy_settings(settings: TuiSettings) -> list[ModelProfile]:
    """Build initial SettingsManager profiles from the previous TUI store."""

    provider_settings = _legacy_provider_settings(settings)
    model_configs = {
        provider_id: configuration
        for provider_id, provider in provider_settings.items()
        if (configuration := _model_configuration_from_provider(provider_id, provider)) is not None
    }
    profiles: list[ModelProfile] = []
    for provider_id, configuration in model_configs.items():
        subagent_profile_id = provider_settings[provider_id].subagent_profile_id
        subagent_model = (
            replace(model_configs[subagent_profile_id])
            if subagent_profile_id in model_configs
            else None
        )
        profiles.append(
            ModelProfile(
                profile_id=provider_id,
                main_model=configuration,
                subagent_model=subagent_model,
            )
        )
    return profiles


def _profiles_with_selected_first(
    profiles: list[ModelProfile],
    selected_provider: str | None,
) -> list[ModelProfile]:
    if not selected_provider:
        return profiles
    selected = [profile for profile in profiles if profile.profile_id == selected_provider]
    if not selected:
        return profiles
    return selected + [profile for profile in profiles if profile.profile_id != selected_provider]


def _load_model_profiles() -> tuple[list[ModelProfile], str | None, str | None]:
    preferences = load_user_preferences()
    profiles = SettingsManager.load_model_profiles()
    if profiles:
        return profiles, preferences.selected_provider, preferences.verification_method

    legacy_settings = load_legacy_settings()
    profiles = _model_profiles_from_legacy_settings(legacy_settings)
    if not profiles:
        profiles = [SettingsManager.default_model_profile()]
    else:
        profiles = _profiles_with_selected_first(profiles, preferences.selected_provider)
    try:
        SettingsManager.save_model_profiles(profiles)
    except OSError:
        # Creating the generated default profile is best-effort. Build/test
        # containers may mount the checkout read-only, but the screen can still
        # operate from the in-memory profile.
        pass
    return profiles, preferences.selected_provider, preferences.verification_method


def settings_from_model_profiles(
    profiles: Iterable[ModelProfile],
    *,
    selected_provider: str | None = None,
    verification_method: str | None = None,
) -> TuiSettings:
    """Convert SettingsManager model profiles into the TUI view model."""

    profile_list = list(profiles)
    if len(profile_list) > 1:
        profile_list = [
            profile
            for profile in profile_list
            if not SettingsManager.is_default_auto_profile(profile)
        ]
    profiles_by_id = {profile.profile_id: profile for profile in profile_list}
    settings = TuiSettings()
    settings.providers = {}

    for profile in profile_list:
        configuration = profile.main_model
        provider = configuration.provider
        provider_type = _provider_type_value(configuration)
        settings.providers[profile.profile_id] = ProviderSettings(
            type=provider_type,
            enabled=True,
            api_key=provider.api_key or "",
            base_url=provider.base_url or "",
            model=configuration.model_name,
            reasoning_effort=configuration.reasoning_effort,
            subagent_profile_id=_subagent_profile_id(profile, profiles_by_id),
            wire_api=_wire_api_value(configuration),
        )

        if provider_type == "copilot":
            copilot = settings.get_sdk("copilot")
            copilot.enabled = True
            copilot.api_key = provider.api_key or ""
            copilot.model = configuration.model_name
            copilot.reasoning_effort = configuration.reasoning_effort

    if not settings.providers:
        settings.providers[DEFAULT_PROVIDER_ID] = ProviderSettings(type="copilot")

    provider_ids = set(settings.providers)
    if selected_provider in provider_ids:
        settings.selected_provider = selected_provider or DEFAULT_PROVIDER_ID
    elif profile_list:
        settings.selected_provider = profile_list[0].profile_id
    else:
        settings.selected_provider = DEFAULT_PROVIDER_ID

    settings.selected_sdk = "copilot"
    if verification_method in {"hax", "aeneas"}:
        settings.verification_method = verification_method or settings.verification_method

    return settings


def load_screen_settings() -> tuple[TuiSettings, ResolvedAppConfig]:
    """Load SettingsManager profiles together with env-resolved runtime values."""

    profiles, selected_provider, verification_method = _load_model_profiles()
    persisted = settings_from_model_profiles(
        profiles,
        selected_provider=selected_provider,
        verification_method=verification_method,
    )
    resolved = resolve_runtime_settings(persisted)
    return persisted, resolved


def load_flat_runtime_config() -> dict[str, object]:
    """Return backward-compatible flat config keys."""

    _, resolved = load_screen_settings()
    return flatten_settings(resolved)
