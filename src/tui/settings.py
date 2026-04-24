"""Persistent settings helpers for the Textual UI package."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from src.tui.models import ResolvedAppConfig, ResolvedSdkConfig, TuiSettings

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
    "claude": {
        "api_key": "ANTHROPIC_API_KEY",
        "model": "CLAUDE_MODEL",
        "reasoning_effort": "CLAUDE_REASONING_EFFORT",
    },
}

GLOBAL_ENV_KEYS: dict[str, str] = {
    "selected_sdk": "RUST_VERIFICATION_SDK",
    "verification_method": "RUST_VERIFICATION_METHOD",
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
    elif isinstance(legacy_sdk, str) and legacy_sdk:
        settings.selected_sdk = legacy_sdk

    verification_method = data.get("verification_method")
    if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
        settings.verification_method = verification_method

    copilot = settings.get_sdk("copilot")
    opencode = settings.get_sdk("opencode")
    claude = settings.get_sdk("claude")
    copilot_model = data.get("copilot_model")
    if not isinstance(copilot_model, str) or not copilot_model:
        legacy_model = data.get("model")
        if settings.selected_sdk == "copilot" and isinstance(legacy_model, str):
            copilot_model = legacy_model
    if isinstance(copilot_model, str) and copilot_model:
        copilot.model = copilot_model
        copilot.enabled = True

    copilot_reasoning = data.get("copilot_reasoning_effort")
    if not isinstance(copilot_reasoning, str) or not copilot_reasoning:
        legacy_reasoning = data.get("reasoning_effort")
        if isinstance(legacy_reasoning, str):
            copilot_reasoning = legacy_reasoning
    if isinstance(copilot_reasoning, str) and copilot_reasoning:
        copilot.reasoning_effort = copilot_reasoning

    opencode_model = data.get("opencode_model")
    if isinstance(opencode_model, str) and opencode_model:
        opencode.model = opencode_model
        opencode.enabled = True

    claude_model = data.get("claude_model")
    if isinstance(claude_model, str) and claude_model:
        claude.model = claude_model
        claude.enabled = True

    return settings


def _merge_settings(base: TuiSettings, overlay: TuiSettings) -> TuiSettings:
    merged = TuiSettings.from_dict(base.to_dict())

    if overlay.selected_sdk:
        merged.selected_sdk = overlay.selected_sdk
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


def resolve_runtime_settings(
    settings: TuiSettings | None = None,
    *,
    path: Path | None = None,
    legacy_path: Path | None = None,
) -> ResolvedAppConfig:
    """Resolve persisted settings with environment and default fallback."""

    _load_dotenv()
    persisted = settings or load_settings(path, legacy_path=legacy_path)
    selected_sdk = _resolve_global_value(
        persisted.selected_sdk,
        GLOBAL_ENV_KEYS["selected_sdk"],
        "copilot",
    )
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

    return ResolvedAppConfig(
        selected_sdk=selected_sdk,
        verification_method=verification_method,
        sdks=resolved_sdks,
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
    }
    if "copilot" in resolved.sdks:
        flat["copilot_model"] = resolved.sdks["copilot"].model
        if resolved.sdks["copilot"].reasoning_effort:
            flat["copilot_reasoning_effort"] = resolved.sdks["copilot"].reasoning_effort
        flat["copilot_api_key"] = resolved.sdks["copilot"].api_key
    if "opencode" in resolved.sdks:
        flat["opencode_model"] = resolved.sdks["opencode"].model
        flat["opencode_api_key"] = resolved.sdks["opencode"].api_key
    if "claude" in resolved.sdks:
        flat["claude_model"] = resolved.sdks["claude"].model
        flat["claude_api_key"] = resolved.sdks["claude"].api_key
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

    return current
