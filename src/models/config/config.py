"""Backward-compatible configuration helpers backed by the new TUI settings layer."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
from typing import Any, Optional

from src.tui.config.services.auth import _fetch_github_user
from src.tui.config.services.settings_persistence import save_sdk_preferences
from src.tui.settings import (
    LEGACY_CONFIG_PATH as DEFAULT_CONFIG_PATH,
    flatten_settings,
    load_settings,
    resolve_runtime_settings,
)


# Backward-compatible names used by older tests and call sites.
CONFIG_PATH = DEFAULT_CONFIG_PATH
LEGACY_CONFIG_PATH = Path(__file__).parent / "config.yaml"

class WireApiKind(Enum):
    COMPLETIONS = "completions"
    RESPONSES = "responses"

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


def load_config() -> dict[str, Any]:
    """Return compatibility keys resolved from persisted settings and env fallback."""

    legacy_path = CONFIG_PATH if CONFIG_PATH != DEFAULT_CONFIG_PATH else None
    settings = load_settings(legacy_path=legacy_path)
    return flatten_settings(resolve_runtime_settings(settings, legacy_path=legacy_path))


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
    """Resolve the configured GitHub token through the shared settings layer."""

    env_token = os.environ.get("GITHUB_TOKEN", "")
    if env_token:
        return env_token
    token = resolve_runtime_settings().sdks.get("copilot")
    if token and token.api_key:
        return token.api_key
    provider = resolve_runtime_settings().providers.get("copilot")
    if provider and provider.api_key:
        return provider.api_key
    raise EnvironmentError(
        "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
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
