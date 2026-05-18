"""Persistent settings helpers for the Textual UI package."""
# mypy: ignore-errors
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from src.tui.models import (
    ProviderSettings,
    ResolvedAppConfig,
    ResolvedProviderConfig,
    ResolvedSdkConfig,
    TuiSettings,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PREFERENCES_ENV_VAR = "RUST_VERIFICATION_PREFERENCES"


def _default_preferences_path() -> Path:
    explicit = os.environ.get(PREFERENCES_ENV_VAR)
    if explicit:
        return Path(explicit).expanduser()
    return REPO_ROOT / ".project-config" / "user_preferences.json"


def _default_legacy_config_path() -> Path:
    explicit = os.environ.get("RUST_VERIFICATION_CONFIG")
    if explicit:
        return Path(explicit).expanduser()

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        return Path(xdg_config_home).expanduser() / "rust-verification" / "config.yaml"

    return Path.home() / ".config" / "rust-verification" / "config.yaml"


PREFERENCES_PATH = _default_preferences_path()
LEGACY_CONFIG_PATH = _default_legacy_config_path()
LEGACY_REPO_CONFIG_PATH = Path(__file__).resolve().parents[1] / "models" / "config" / "config.yaml"
DEFAULT_PROVIDER_ID = "default"
VALID_BENCHMARK_TYPES = {"rust_code", "natural_language", "cargo_crate", "predefined_task"}
VALID_TURN_TYPES = {"continuous", "sequential"}


@dataclass(slots=True)
class UserPreferences:
    """Persisted UI selections that are not part of model_config.json."""

    selected_provider: str = DEFAULT_PROVIDER_ID
    verification_method: str = "aeneas"
    benchmark_type: str = "rust_code"
    predefined_task_id: str = ""
    turn_type: str = "continuous"
    max_retries: int = 1

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "UserPreferences":
        prefs = cls()
        if not isinstance(data, dict):
            return prefs
        selected_provider = data.get("selected_provider")
        if isinstance(selected_provider, str) and selected_provider.strip():
            prefs.selected_provider = selected_provider
        verification_method = data.get("verification_method")
        if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
            prefs.verification_method = verification_method
        benchmark_type = data.get("benchmark_type")
        if isinstance(benchmark_type, str) and benchmark_type in VALID_BENCHMARK_TYPES:
            prefs.benchmark_type = benchmark_type
        predefined_task_id = data.get("predefined_task_id")
        if isinstance(predefined_task_id, str):
            prefs.predefined_task_id = predefined_task_id
        turn_type = data.get("turn_type")
        if isinstance(turn_type, str) and turn_type in VALID_TURN_TYPES:
            prefs.turn_type = turn_type
        max_retries = data.get("max_retries")
        if isinstance(max_retries, int) and max_retries >= 0:
            prefs.max_retries = max_retries
        return prefs

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "selected_provider": self.selected_provider,
            "verification_method": self.verification_method,
            "benchmark_type": self.benchmark_type,
            "turn_type": self.turn_type,
            "max_retries": self.max_retries,
        }
        if self.predefined_task_id:
            payload["predefined_task_id"] = self.predefined_task_id
        return payload

SDK_ENV_KEYS: dict[str, dict[str, str]] = {
    "copilot": {
        "api_key": "GITHUB_TOKEN",
        "model": "COPILOT_MODEL",
        "reasoning_effort": "COPILOT_REASONING_EFFORT",
    },
}

GLOBAL_ENV_KEYS: dict[str, str] = {
    "selected_sdk": "RUST_VERIFICATION_SDK",
    "selected_provider": "RUST_VERIFICATION_PROVIDER",
    "verification_method": "RUST_VERIFICATION_METHOD",
}

PROVIDER_ENV_KEYS: dict[str, dict[str, str]] = {
    "copilot": {
        "api_key": "GITHUB_TOKEN",
        "model": "COPILOT_MODEL",
        "reasoning_effort": "COPILOT_REASONING_EFFORT",
    },
    "ollama": {
        "api_key": "OLLAMA_API_KEY",
        "base_url": "OLLAMA_BASE_URL",
        "model": "OLLAMA_MODEL",
        "wire_api": "OLLAMA_WIRE_API",
    },
    "openai": {
        "api_key": "OPENAI_API_KEY",
        "base_url": "OPENAI_BASE_URL",
        "model": "OPENAI_MODEL",
        "wire_api": "OPENAI_WIRE_API",
    },
    "anthropic": {
        "api_key": "ANTHROPIC_API_KEY",
        "base_url": "ANTHROPIC_BASE_URL",
        "model": "ANTHROPIC_MODEL",
        "wire_api": "ANTHROPIC_WIRE_API",
    },
    "openai-compatible": {
        "api_key": "OPENAI_COMPATIBLE_API_KEY",
        "base_url": "OPENAI_COMPATIBLE_BASE_URL",
        "model": "OPENAI_COMPATIBLE_MODEL",
        "wire_api": "OPENAI_COMPATIBLE_WIRE_API",
    },
}


def _load_dotenv() -> None:
    """Load the project .env file when python-dotenv is available."""

    try:
        from dotenv import load_dotenv
    except Exception:
        return
    load_dotenv(REPO_ROOT / ".env")





def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open(encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _normalize_legacy_config(data: dict[str, Any]) -> TuiSettings:
    settings = TuiSettings()

    selected_sdk = data.get("selected_sdk")
    legacy_sdk = data.get("sdk")
    if isinstance(selected_sdk, str) and selected_sdk:
        settings.selected_sdk = selected_sdk
        settings.selected_provider = DEFAULT_PROVIDER_ID if selected_sdk == "copilot" else selected_sdk
    elif isinstance(legacy_sdk, str) and legacy_sdk:
        settings.selected_sdk = legacy_sdk
        settings.selected_provider = DEFAULT_PROVIDER_ID if legacy_sdk == "copilot" else legacy_sdk

    verification_method = data.get("verification_method")
    if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
        settings.verification_method = verification_method

    copilot = settings.get_sdk("copilot")
    copilot_provider = settings.get_provider(DEFAULT_PROVIDER_ID)
    copilot_provider.type = "copilot"

    copilot_model = data.get("copilot_model")
    if not isinstance(copilot_model, str) or not copilot_model:
        legacy_model = data.get("model")
        if settings.selected_sdk == "copilot" and isinstance(legacy_model, str):
            copilot_model = legacy_model
    if isinstance(copilot_model, str) and copilot_model:
        copilot.model = copilot_model
        copilot.enabled = True
        copilot_provider.model = copilot_model
        copilot_provider.enabled = True

    copilot_reasoning = data.get("copilot_reasoning_effort")
    if not isinstance(copilot_reasoning, str) or not copilot_reasoning:
        legacy_reasoning = data.get("reasoning_effort")
        if isinstance(legacy_reasoning, str):
            copilot_reasoning = legacy_reasoning
    if isinstance(copilot_reasoning, str) and copilot_reasoning:
        copilot.reasoning_effort = copilot_reasoning
        copilot_provider.reasoning_effort = copilot_reasoning

    return settings


def _merge_settings(base: TuiSettings, overlay: TuiSettings) -> TuiSettings:
    merged = TuiSettings.from_dict(base.to_dict())

    if overlay.selected_sdk:
        merged.selected_sdk = overlay.selected_sdk
    if overlay.selected_provider:
        merged.selected_provider = overlay.selected_provider
    if overlay.verification_method in {"hax", "aeneas"}:
        merged.verification_method = overlay.verification_method

    for sdk_id, overlay_sdk in overlay.sdks.items():
        target = merged.get_sdk(sdk_id)
        if overlay_sdk.enabled:
            target.enabled = True
        if overlay_sdk.api_key:
            target.api_key = overlay_sdk.api_key
        if overlay_sdk.model:
            target.model = overlay_sdk.model
        if overlay_sdk.reasoning_effort is not None:
            target.reasoning_effort = overlay_sdk.reasoning_effort
        if overlay_sdk.extra:
            target.extra.update(overlay_sdk.extra)

    for provider_id, overlay_provider in overlay.providers.items():
        provider_target = merged.get_provider(provider_id)
        if overlay_provider.type:
            provider_target.type = overlay_provider.type
        if overlay_provider.enabled:
            provider_target.enabled = True
        if overlay_provider.api_key:
            provider_target.api_key = overlay_provider.api_key
        if overlay_provider.base_url:
            provider_target.base_url = overlay_provider.base_url
        if overlay_provider.model:
            provider_target.model = overlay_provider.model
        if overlay_provider.reasoning_effort is not None:
            provider_target.reasoning_effort = overlay_provider.reasoning_effort
        if overlay_provider.subagent_profile_id is not None:
            provider_target.subagent_profile_id = overlay_provider.subagent_profile_id
        if overlay_provider.wire_api:
            provider_target.wire_api = overlay_provider.wire_api
        if overlay_provider.bearer_token:
            provider_target.bearer_token = overlay_provider.bearer_token
        if overlay_provider.extra:
            provider_target.extra.update(overlay_provider.extra)

    return merged


def _legacy_settings(legacy_path: Path | None = None) -> TuiSettings:
    for path in [legacy_path or LEGACY_CONFIG_PATH, LEGACY_REPO_CONFIG_PATH]:
        data = _read_yaml(path)
        if data:
            return _normalize_legacy_config(data)
    return TuiSettings()


def _ensure_settings_defaults(settings: TuiSettings) -> TuiSettings:
    settings.get_sdk("copilot")
    if not settings.providers:
        settings.providers[DEFAULT_PROVIDER_ID] = ProviderSettings(type="copilot")
    default_provider = settings.providers.get(DEFAULT_PROVIDER_ID)
    if default_provider is not None and not default_provider.type:
        default_provider.type = "copilot"
    return settings


def load_user_preferences(path: Path | None = None) -> UserPreferences:
    """Load persisted UI preferences from JSON."""

    _load_dotenv()
    json_path = path or PREFERENCES_PATH
    if json_path.is_file():
        return UserPreferences.from_dict(_read_json(json_path))
    legacy = _legacy_settings()
    return UserPreferences(
        selected_provider=legacy.selected_provider,
        verification_method=legacy.verification_method,
    )


def save_user_preferences(preferences: UserPreferences, path: Path | None = None) -> Path:
    """Persist UI preferences to JSON."""

    json_path = path or PREFERENCES_PATH
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(preferences.to_dict(), handle, indent=2, sort_keys=True)
    return json_path


def update_user_preferences(
    *,
    selected_provider: str | None = None,
    verification_method: str | None = None,
    benchmark_type: str | None = None,
    predefined_task_id: str | None = None,
    turn_type: str | None = None,
    max_retries: int | None = None,
    preferences: UserPreferences | None = None,
) -> UserPreferences:
    """Update persisted preferences while preserving unrelated values."""

    current = preferences or load_user_preferences()
    if isinstance(selected_provider, str) and selected_provider.strip():
        current.selected_provider = selected_provider
    if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
        current.verification_method = verification_method
    if isinstance(benchmark_type, str) and benchmark_type in VALID_BENCHMARK_TYPES:
        current.benchmark_type = benchmark_type
    if predefined_task_id is not None:
        current.predefined_task_id = predefined_task_id
    if isinstance(turn_type, str) and turn_type in VALID_TURN_TYPES:
        current.turn_type = turn_type
    if isinstance(max_retries, int) and max_retries >= 0:
        current.max_retries = max_retries
    try:
        save_user_preferences(current)
    except OSError:
        # Preference persistence should not crash the TUI in read-only test or
        # container mounts. The in-memory update is still returned to callers.
        pass
    return current


def load_legacy_settings(
    *,
    legacy_path: Path | None = None,
) -> TuiSettings:
    """Load legacy settings from YAML config files."""

    return _legacy_settings(legacy_path)


def _resolve_global_value(saved: str, env_var: str, default: str) -> str:
    env_value = os.environ.get(env_var, "")
    return saved or env_value or default


def _resolve_selected_provider(persisted: TuiSettings) -> str:
    env_provider = os.environ.get(GLOBAL_ENV_KEYS["selected_provider"], "")
    env_legacy_sdk = os.environ.get(GLOBAL_ENV_KEYS["selected_sdk"], "")
    if env_provider:
        return env_provider
    if persisted.selected_provider:
        return persisted.selected_provider
    legacy_selection = env_legacy_sdk or persisted.selected_sdk
    if legacy_selection and legacy_selection != "copilot":
        return legacy_selection
    return DEFAULT_PROVIDER_ID


def _provider_profiles_from_env() -> dict[str, ProviderSettings]:
    """Return provider profiles encoded in RUST_VERIFICATION_PROVIDER_PROFILES_JSON."""

    raw = os.environ.get("RUST_VERIFICATION_PROVIDER_PROFILES_JSON", "")
    if not raw.strip():
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    profiles: dict[str, ProviderSettings] = {}
    for provider_id, provider_payload in payload.items():
        if not isinstance(provider_id, str) or not provider_id:
            continue
        if not isinstance(provider_payload, dict):
            continue
        profiles[provider_id] = ProviderSettings.from_dict(provider_payload)
    return profiles


def _provider_env_overlay(provider_id: str, provider_type: str) -> ProviderSettings:
    env_keys = PROVIDER_ENV_KEYS.get(provider_id) or PROVIDER_ENV_KEYS.get(provider_type, {})
    return ProviderSettings(
        type=provider_type,
        enabled=any(os.environ.get(env_key, "") for env_key in env_keys.values()),
        api_key=os.environ.get(env_keys.get("api_key", ""), ""),
        base_url=os.environ.get(env_keys.get("base_url", ""), ""),
        model=os.environ.get(env_keys.get("model", ""), ""),
        reasoning_effort=os.environ.get(env_keys.get("reasoning_effort", ""), "") or None,
        wire_api=os.environ.get(env_keys.get("wire_api", ""), ""),
        bearer_token=os.environ.get(env_keys.get("bearer_token", ""), ""),
    )


def _resolve_sdk_config(sdk_id: str, sdk: Any) -> ResolvedSdkConfig:
    env_keys = SDK_ENV_KEYS.get(sdk_id, {})
    env_reasoning = os.environ.get(env_keys.get("reasoning_effort", ""), "")
    reasoning_effort = sdk.reasoning_effort
    if reasoning_effort is None and env_reasoning:
        reasoning_effort = env_reasoning
    return ResolvedSdkConfig(
        sdk_id=sdk_id,
        enabled=bool(sdk.enabled or any(os.environ.get(key, "") for key in env_keys.values())),
        api_key=sdk.api_key or os.environ.get(env_keys.get("api_key", ""), ""),
        model=sdk.model or os.environ.get(env_keys.get("model", ""), ""),
        reasoning_effort=reasoning_effort,
        extra=dict(sdk.extra),
    )


def _resolve_provider_config(
    provider_id: str,
    provider: ProviderSettings,
    *,
    fallback_sdk: ResolvedSdkConfig | None = None,
) -> ResolvedProviderConfig:
    provider_type = provider.type or ("copilot" if provider_id == DEFAULT_PROVIDER_ID else provider_id)
    env_overlay = _provider_env_overlay(provider_id, provider_type)
    reasoning_effort = provider.reasoning_effort
    if reasoning_effort is None and fallback_sdk is not None:
        reasoning_effort = fallback_sdk.reasoning_effort
    if reasoning_effort is None:
        reasoning_effort = env_overlay.reasoning_effort
    return ResolvedProviderConfig(
        provider_id=provider_id,
        type=provider_type,
        enabled=bool(
            provider.enabled
            or env_overlay.enabled
            or (fallback_sdk.enabled if fallback_sdk is not None else False)
        ),
        api_key=provider.api_key or (fallback_sdk.api_key if fallback_sdk else "") or env_overlay.api_key,
        base_url=provider.base_url or env_overlay.base_url,
        model=provider.model or (fallback_sdk.model if fallback_sdk else "") or env_overlay.model,
        reasoning_effort=reasoning_effort,
        subagent_profile_id=provider.subagent_profile_id,
        wire_api=provider.wire_api or env_overlay.wire_api,
        bearer_token=provider.bearer_token or env_overlay.bearer_token,
        extra=dict(provider.extra),
    )


def resolve_runtime_settings(settings: TuiSettings | None = None) -> ResolvedAppConfig:
    """Apply environment fallback to persisted TUI settings."""

    _load_dotenv()
    persisted = _ensure_settings_defaults(
        TuiSettings.from_dict(settings.to_dict()) if settings is not None else TuiSettings()
    )
    selected_sdk = _resolve_global_value(
        persisted.selected_sdk,
        GLOBAL_ENV_KEYS["selected_sdk"],
        "copilot",
    )
    selected_provider = _resolve_selected_provider(persisted)
    verification_method = _resolve_global_value(
        persisted.verification_method,
        GLOBAL_ENV_KEYS["verification_method"],
        "aeneas",
    )

    sdk_ids = set(persisted.sdks) | set(SDK_ENV_KEYS)
    sdks = {
        sdk_id: _resolve_sdk_config(sdk_id, persisted.get_sdk(sdk_id))
        for sdk_id in sorted(sdk_ids)
    }

    provider_settings = dict(persisted.providers)
    provider_settings.update(_provider_profiles_from_env())
    if selected_provider not in provider_settings:
        provider_settings[selected_provider] = ProviderSettings(
            type="copilot" if selected_provider == DEFAULT_PROVIDER_ID else selected_provider
        )

    providers = {
        provider_id: _resolve_provider_config(
            provider_id,
            provider,
            fallback_sdk=sdks.get("copilot") if provider.type == "copilot" else None,
        )
        for provider_id, provider in sorted(provider_settings.items())
    }

    return ResolvedAppConfig(
        selected_sdk=selected_sdk,
        selected_provider=selected_provider,
        verification_method=verification_method,
        sdks=sdks,
        providers=providers,
    )





def flatten_settings(config: ResolvedAppConfig | TuiSettings | None = None) -> dict[str, Any]:
    """Return compatibility keys used by older code paths."""

    resolved = (
        resolve_runtime_settings(config)
        if isinstance(config, TuiSettings)
        else config
        if isinstance(config, ResolvedAppConfig)
        else resolve_runtime_settings()
    )
    flat: dict[str, Any] = {
        "selected_sdk": resolved.selected_sdk,
        "selected_provider": resolved.selected_provider,
        "verification_method": resolved.verification_method,
        "sdks": {
            sdk_id: {
                "enabled": sdk.enabled,
                "api_key": sdk.api_key,
                "model": sdk.model,
                "reasoning_effort": sdk.reasoning_effort,
                "extra": dict(sdk.extra),
            }
            for sdk_id, sdk in resolved.sdks.items()
        },
        "providers": {
            provider_id: {
                "type": provider.type,
                "enabled": provider.enabled,
                "api_key": provider.api_key,
                "base_url": provider.base_url,
                "model": provider.model,
                "reasoning_effort": provider.reasoning_effort,
                "subagent_profile_id": provider.subagent_profile_id,
                "wire_api": provider.wire_api,
                "bearer_token": provider.bearer_token,
                "extra": dict(provider.extra),
            }
            for provider_id, provider in resolved.providers.items()
        },
    }
    if "copilot" in resolved.sdks:
        flat["copilot_model"] = resolved.sdks["copilot"].model
        if resolved.sdks["copilot"].reasoning_effort:
            flat["copilot_reasoning_effort"] = resolved.sdks["copilot"].reasoning_effort
        flat["copilot_api_key"] = resolved.sdks["copilot"].api_key
        flat["model"] = resolved.sdks["copilot"].model
        if resolved.sdks["copilot"].reasoning_effort:
            flat["reasoning_effort"] = resolved.sdks["copilot"].reasoning_effort
    for provider_id, provider in resolved.providers.items():
        flat[f"{provider_id}_model"] = provider.model
        if provider.reasoning_effort:
            flat[f"{provider_id}_reasoning_effort"] = provider.reasoning_effort
    return flat
