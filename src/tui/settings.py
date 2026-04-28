"""Persistent settings helpers for the Textual UI package."""

from __future__ import annotations

import json
import os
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
SETTINGS_ENV_VAR = "RUST_VERIFICATION_SETTINGS"


def _default_settings_path() -> Path:
    explicit = os.environ.get(SETTINGS_ENV_VAR)
    if explicit:
        return Path(explicit).expanduser()
    return REPO_ROOT / ".project-config" / "agent_settings.json"


def _default_legacy_config_path() -> Path:
    explicit = os.environ.get("RUST_VERIFICATION_CONFIG")
    if explicit:
        return Path(explicit).expanduser()

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        return Path(xdg_config_home).expanduser() / "rust-verification" / "config.yaml"

    return Path.home() / ".config" / "rust-verification" / "config.yaml"


SETTINGS_PATH = _default_settings_path()
LEGACY_CONFIG_PATH = _default_legacy_config_path()
LEGACY_REPO_CONFIG_PATH = Path(__file__).resolve().parents[1] / "models" / "config" / "config.yaml"
DEFAULT_PROVIDER_ID = "default"

SDK_ENV_KEYS: dict[str, dict[str, str]] = {
    "copilot": {
        "api_key": "GITHUB_TOKEN",
        "model": "COPILOT_MODEL",
        "reasoning_effort": "COPILOT_REASONING_EFFORT",
    },
    "opencode": {
        "api_key": "OPENCODE_API_KEY",
        "model": "OPENCODE_MODEL",
        "reasoning_effort": "OPENCODE_REASONING_EFFORT",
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
    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
    except ImportError:
        return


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
    opencode = settings.get_sdk("opencode")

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

    opencode_model = data.get("opencode_model")
    if isinstance(opencode_model, str) and opencode_model:
        opencode.model = opencode_model
        opencode.enabled = True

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


def load_settings(
    path: Path | None = None,
    *,
    legacy_path: Path | None = None,
) -> TuiSettings:
    """Load persisted settings, preferring JSON and falling back to legacy YAML."""

    json_path = path or SETTINGS_PATH
    base = _legacy_settings(legacy_path)
    json_settings = TuiSettings.from_dict(_read_json(json_path))
    return _merge_settings(base, json_settings)


def save_settings(settings: TuiSettings, path: Path | None = None) -> Path:
    """Persist TUI settings to JSON."""

    json_path = path or SETTINGS_PATH
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(settings.to_dict(), handle, indent=2, sort_keys=True)
    return json_path


def migrate_legacy_config(
    path: Path | None = None,
    *,
    legacy_path: Path | None = None,
) -> Path | None:
    """Write the current legacy settings into the JSON store when no JSON exists yet."""

    json_path = path or SETTINGS_PATH
    if json_path.exists():
        return json_path
    legacy_settings = _legacy_settings(legacy_path)
    if legacy_settings == TuiSettings():
        return None
    return save_settings(legacy_settings, json_path)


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


def resolve_runtime_settings(
    settings: TuiSettings | None = None,
    *,
    path: Path | None = None,
    legacy_path: Path | None = None,
) -> ResolvedAppConfig:
    """Resolve persisted settings with environment and default fallback."""

    _load_dotenv()
    persisted = settings or load_settings(path, legacy_path=legacy_path)
    selected_provider = _resolve_selected_provider(persisted)
    selected_sdk = _resolve_global_value(
        persisted.selected_sdk,
        GLOBAL_ENV_KEYS["selected_sdk"],
        "copilot",
    )
    if selected_provider != "opencode":
        selected_sdk = "copilot"
    verification_method = _resolve_global_value(
        persisted.verification_method,
        GLOBAL_ENV_KEYS["verification_method"],
        "aeneas",
    )
    if verification_method not in {"hax", "aeneas"}:
        verification_method = "aeneas"

    resolved_sdks: dict[str, ResolvedSdkConfig] = {}
    known_sdk_ids = set(persisted.sdks.keys()) | set(SDK_ENV_KEYS.keys())
    for sdk_id in sorted(known_sdk_ids):
        sdk_settings = persisted.get_sdk(sdk_id)
        env_keys = SDK_ENV_KEYS.get(sdk_id, {})
        resolved_sdks[sdk_id] = ResolvedSdkConfig(
            sdk_id=sdk_id,
            enabled=sdk_settings.enabled or bool(sdk_settings.api_key or sdk_settings.model),
            api_key=sdk_settings.api_key or os.environ.get(env_keys.get("api_key", ""), ""),
            model=sdk_settings.model or os.environ.get(env_keys.get("model", ""), ""),
            reasoning_effort=(
                sdk_settings.reasoning_effort
                or os.environ.get(env_keys.get("reasoning_effort", ""), "")
            ),
            extra=dict(sdk_settings.extra),
        )

    provider_settings: dict[str, ProviderSettings] = {
        provider_id: ProviderSettings.from_dict(provider.to_dict())
        for provider_id, provider in persisted.providers.items()
    }
    provider_settings.update(_provider_profiles_from_env())

    provider_settings.setdefault(DEFAULT_PROVIDER_ID, ProviderSettings(type="copilot"))
    if selected_provider not in provider_settings and selected_provider in PROVIDER_ENV_KEYS:
        provider_settings[selected_provider] = ProviderSettings(type=selected_provider)

    # Mirror legacy SDK settings into the default hosted Copilot provider for compatibility.
    copilot_legacy = resolved_sdks.get("copilot")
    copilot_provider = provider_settings.setdefault(DEFAULT_PROVIDER_ID, ProviderSettings(type="copilot"))
    copilot_provider.type = "copilot"
    if copilot_legacy:
        copilot_provider.enabled = copilot_provider.enabled or copilot_legacy.enabled
        copilot_provider.api_key = copilot_provider.api_key or copilot_legacy.api_key
        copilot_provider.model = copilot_provider.model or copilot_legacy.model
        copilot_provider.reasoning_effort = (
            copilot_provider.reasoning_effort or copilot_legacy.reasoning_effort or None
        )

    resolved_providers: dict[str, ResolvedProviderConfig] = {}
    for provider_id, provider in sorted(provider_settings.items()):
        env_overlay = _provider_env_overlay(provider_id, provider.type or provider_id)
        resolved_providers[provider_id] = ResolvedProviderConfig(
            provider_id=provider_id,
            type=provider.type or provider_id,
            enabled=provider.enabled
            or env_overlay.enabled
            or bool(
                provider.api_key
                or provider.base_url
                or provider.model
                or env_overlay.api_key
                or env_overlay.base_url
                or env_overlay.model
            ),
            api_key=provider.api_key or env_overlay.api_key,
            base_url=provider.base_url or env_overlay.base_url,
            model=provider.model or env_overlay.model,
            reasoning_effort=(
                provider.reasoning_effort or env_overlay.reasoning_effort or ""
            ),
            wire_api=provider.wire_api or env_overlay.wire_api,
            bearer_token=provider.bearer_token or env_overlay.bearer_token,
            extra=dict(provider.extra),
        )

    return ResolvedAppConfig(
        selected_sdk=selected_sdk,
        selected_provider=selected_provider,
        verification_method=verification_method,
        sdks=resolved_sdks,
        providers=resolved_providers,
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
    if "opencode" in resolved.sdks:
        flat["opencode_model"] = resolved.sdks["opencode"].model
        flat["opencode_api_key"] = resolved.sdks["opencode"].api_key
    for provider_id, provider in resolved.providers.items():
        flat[f"{provider_id}_model"] = provider.model
        if provider.reasoning_effort:
            flat[f"{provider_id}_reasoning_effort"] = provider.reasoning_effort
    return flat


def update_sdk_settings(
    sdk_id: str,
    *,
    model: str | None = None,
    reasoning_effort: str | None = None,
    clear_reasoning_effort: bool = False,
    api_key: str | None = None,
    verification_method: str | None = None,
    selected_sdk: str | None = None,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Update persisted settings while preserving unrelated SDK entries."""

    current = TuiSettings.from_dict((settings or load_settings()).to_dict())
    current.selected_sdk = selected_sdk or sdk_id or current.selected_sdk
    if verification_method in {"hax", "aeneas"}:
        current.verification_method = verification_method

    sdk_settings = current.get_sdk(sdk_id)
    sdk_settings.enabled = True
    if model is not None:
        sdk_settings.model = model
    if clear_reasoning_effort:
        sdk_settings.reasoning_effort = ""
    elif reasoning_effort is not None:
        sdk_settings.reasoning_effort = reasoning_effort
    if api_key is not None:
        sdk_settings.api_key = api_key

    if sdk_id == "copilot":
        provider_settings = current.get_provider(DEFAULT_PROVIDER_ID)
        provider_settings.type = "copilot"
        provider_settings.enabled = True
        if model is not None:
            provider_settings.model = model
        if clear_reasoning_effort:
            provider_settings.reasoning_effort = ""
        elif reasoning_effort is not None:
            provider_settings.reasoning_effort = reasoning_effort
        if api_key is not None:
            provider_settings.api_key = api_key
        selected = selected_sdk or sdk_id
        current.selected_provider = (
            DEFAULT_PROVIDER_ID if selected == "copilot" else selected or current.selected_provider
        )

    return current


def update_provider_settings(
    provider_id: str,
    *,
    provider_type: str | None = None,
    model: str | None = None,
    reasoning_effort: str | None = None,
    clear_reasoning_effort: bool = False,
    api_key: str | None = None,
    base_url: str | None = None,
    wire_api: str | None = None,
    bearer_token: str | None = None,
    verification_method: str | None = None,
    selected_provider: str | None = None,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Update one provider profile while preserving unrelated entries."""

    current = TuiSettings.from_dict((settings or load_settings()).to_dict())
    current.selected_provider = selected_provider or provider_id or current.selected_provider
    current.selected_sdk = "copilot"
    if verification_method in {"hax", "aeneas"}:
        current.verification_method = verification_method

    provider_settings = current.get_provider(provider_id)
    provider_settings.enabled = True
    if provider_type is not None:
        provider_settings.type = provider_type
    if model is not None:
        provider_settings.model = model
    if clear_reasoning_effort:
        provider_settings.reasoning_effort = ""
    elif reasoning_effort is not None:
        provider_settings.reasoning_effort = reasoning_effort
    if api_key is not None:
        provider_settings.api_key = api_key
    if base_url is not None:
        provider_settings.base_url = base_url
    if wire_api is not None:
        provider_settings.wire_api = wire_api
    if bearer_token is not None:
        provider_settings.bearer_token = bearer_token

    if (provider_type or provider_settings.type) == "copilot":
        sdk_settings = current.get_sdk("copilot")
        sdk_settings.enabled = True
        if model is not None:
            sdk_settings.model = model
        if clear_reasoning_effort:
            sdk_settings.reasoning_effort = ""
        elif reasoning_effort is not None:
            sdk_settings.reasoning_effort = reasoning_effort
        if api_key is not None:
            sdk_settings.api_key = api_key

    return current


def delete_provider_settings(
    provider_id: str,
    *,
    settings: TuiSettings | None = None,
) -> TuiSettings:
    """Delete a non-hosted provider profile."""

    current = TuiSettings.from_dict((settings or load_settings()).to_dict())
    if len(current.providers) > 1:
        current.providers.pop(provider_id, None)
    if current.selected_provider == provider_id:
        current.selected_provider = next(iter(current.providers), DEFAULT_PROVIDER_ID)
    if not current.providers:
        current.providers[DEFAULT_PROVIDER_ID] = ProviderSettings(type="copilot")
        current.selected_provider = DEFAULT_PROVIDER_ID
    current.selected_sdk = "copilot"
    return current
