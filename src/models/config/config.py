"""Backward-compatible configuration helpers backed by the new TUI settings layer."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
from typing import Any, Optional

from urllib.request import Request, urlopen

from src.tui.config.services.settings_persistence import save_sdk_preferences
from src.tui.settings import (
    LEGACY_CONFIG_PATH as DEFAULT_CONFIG_PATH,
    flatten_settings,
    load_settings,
    resolve_runtime_settings,
)

REPO_ROOT = Path(__file__).parent.parent.parent.parent

def _fetch_github_user(token: str) -> str | None:
    """Fetch GitHub username using the token via REST API."""

    request = Request(
        "https://api.github.com/user",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            data: dict[str, Any] = json.loads(response.read())
            login = data.get("login")
            return str(login) if isinstance(login, str) else None
    except Exception:
        return None

# Backward-compatible names used by older tests and call sites.
CONFIG_PATH = DEFAULT_CONFIG_PATH
LEGACY_CONFIG_PATH = Path(__file__).parent / "config.yaml"

class WireApiKind(Enum):
    COMPLETIONS = "completions"
    RESPONSES = "responses"


@dataclass(slots=True)
class ResolvedSdkConfig:
    """Runtime settings for a single SDK after fallback resolution."""

    sdk_id: str
    enabled: bool = False
    api_key: str = ""
    model: str = ""
    reasoning_effort: str = ""



@dataclass(slots=True)
class ResolvedAppConfig:
    """Runtime application settings after persisted and env fallback resolution."""

    selected_sdk: str
    selected_provider: str
    verification_method: str
    sdks: dict[str, ResolvedSdkConfig]
    providers: dict[str, ResolvedProviderConfig]

    @property
    def active_sdk(self) -> ResolvedSdkConfig:
        if self.selected_sdk not in self.sdks:
            self.sdks[self.selected_sdk] = ResolvedSdkConfig(sdk_id=self.selected_sdk)
        return self.sdks[self.selected_sdk]

    @property
    def active_provider(self) -> ResolvedProviderConfig:
        if self.selected_provider not in self.providers:
            self.providers[self.selected_provider] = ResolvedProviderConfig(
                provider_id=self.selected_provider,
                type=self.selected_provider,
                api_key=None,
                base_url=None,
                wire_api=None,
                model="",
                bearer_token=None,
                reasoning_effort=None,
            )
        return self.providers[self.selected_provider]

@dataclass(slots=True)
class ResolvedProviderConfig:
    """Runtime settings for one provider profile after fallback resolution."""
    provider_id: str
    wire_api: Optional[WireApiKind]
    bearer_token: Optional[str]
    type: str
    api_key: Optional[str]
    base_url: Optional[str]
    model: str
    reasoning_effort: Optional[str]
    subagent_profile_id: str | None = None
    enabled: bool = False
    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "wire_api": self.wire_api.value if self.wire_api else None,
            "bearer_token": self.bearer_token,
            "type": self.type,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "subagent_profile_id": self.subagent_profile_id,
            "enabled": self.enabled,
        }
    
    

class AgentConfigProviderRegistry:
    """Lazy proxy that avoids importing the TUI registry during config bootstrap."""

    def __new__(cls, *args: Any, **kwargs: Any) -> Any:
        from src.tui.config.services.sdk_registry import (
            AgentConfigProviderRegistry as _AgentConfigProviderRegistry,
        )

        return _AgentConfigProviderRegistry(*args, **kwargs)



def save_config(
    model_id: str,
    reasoning_effort: str | None = None,
    sdk_id: str = "copilot",
    verification_method: str = "aeneas",
) -> None:
    """Persist selected SDK and per-SDK model settings to the JSON settings store."""

    legacy_path = CONFIG_PATH if CONFIG_PATH != DEFAULT_CONFIG_PATH else None
    current = load_settings(legacy_path=legacy_path)
    selected_sdk_settings = current.get_sdk(sdk_id)
    model_to_save = model_id or selected_sdk_settings.model
    resolved = resolve_runtime_settings(current, legacy_path=legacy_path)
    resolved_sdk = resolved.sdks.get(sdk_id)
    api_key_to_keep = selected_sdk_settings.api_key or (
        resolved_sdk.api_key if resolved_sdk else ""
    )
    save_sdk_preferences(
        sdk_id,
        model_id=model_to_save,
        reasoning_effort=reasoning_effort,
        api_key=api_key_to_keep,
        verification_method=verification_method,
        selected_sdk=sdk_id,
        settings=current,
    )


def _get_github_token() -> str:

    env_token = os.environ.get("GITHUB_TOKEN", "")
    if env_token:
        return env_token
    token = resolve_runtime_settings().sdks.get("copilot")
    if token and token.api_key:
        return token.api_key
    app_config: ResolvedAppConfig = resolve_runtime_settings()
    provider: Optional[ResolvedProviderConfig] = app_config.providers.get("copilot")
    if provider and provider.api_key:
        return provider.api_key
    raise EnvironmentError(
        "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
    )

def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
    except ImportError:
        return

def resolve_runtime_settings(
    path: Optional[Path] = None,
    legacy_path: Optional[Path] = None,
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
            subagent_profile_id=provider.subagent_profile_id,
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


__all__ = [
    "AgentConfigProviderRegistry",
    "CONFIG_PATH",
    "DEFAULT_CONFIG_PATH",
    "LEGACY_CONFIG_PATH",
    "_fetch_github_user",
    "_get_github_token",
    "load_config",
    "save_config",
]
