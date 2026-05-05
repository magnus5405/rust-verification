"""Typed models used by the Textual UI package."""
# mypy: ignore-errors
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _default_sdk_map() -> dict[str, "SdkSettings"]:
    return {
        "copilot": SdkSettings(),
    }


def _default_provider_map() -> dict[str, "ProviderSettings"]:
    return {
        "default": ProviderSettings(type="copilot"),
    }


@dataclass(slots=True)
class SdkSettings:
    """Persisted settings for a single SDK."""

    enabled: bool = False
    api_key: str = ""
    model: str = ""
    reasoning_effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "SdkSettings":
        if not isinstance(data, dict):
            return cls()
        extra = data.get("extra")
        reasoning_effort = (
            str(data.get("reasoning_effort", "") or "") if "reasoning_effort" in data else None
        )
        return cls(
            enabled=bool(data.get("enabled", False)),
            api_key=str(data.get("api_key", "") or ""),
            model=str(data.get("model", "") or ""),
            reasoning_effort=reasoning_effort,
            extra=dict(extra) if isinstance(extra, dict) else {},
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "enabled": self.enabled,
            "api_key": self.api_key,
            "model": self.model,
        }
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.extra:
            payload["extra"] = dict(self.extra)
        return payload


@dataclass(slots=True)
class ProviderSettings:
    """Persisted settings for one model provider profile."""

    type: str = "copilot"
    enabled: bool = False
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    reasoning_effort: str | None = None
    subagent_profile_id: str | None = None
    wire_api: str = ""
    bearer_token: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ProviderSettings":
        if not isinstance(data, dict):
            return cls()
        extra = data.get("extra")
        reasoning_effort = (
            str(data.get("reasoning_effort", "") or "") if "reasoning_effort" in data else None
        )
        subagent_profile_id = data.get("subagent_profile_id")
        if not isinstance(subagent_profile_id, str) or not subagent_profile_id.strip():
            subagent_profile_id = None
        return cls(
            type=str(data.get("type", "copilot") or "copilot"),
            enabled=bool(data.get("enabled", False)),
            api_key=str(data.get("api_key", "") or ""),
            base_url=str(data.get("base_url", "") or ""),
            model=str(data.get("model", "") or ""),
            reasoning_effort=reasoning_effort,
            subagent_profile_id=subagent_profile_id,
            wire_api=str(data.get("wire_api", "") or ""),
            bearer_token=str(data.get("bearer_token", "") or ""),
            extra=dict(extra) if isinstance(extra, dict) else {},
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "enabled": self.enabled,
            "model": self.model,
        }
        if self.api_key:
            payload["api_key"] = self.api_key
        if self.base_url:
            payload["base_url"] = self.base_url
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.subagent_profile_id:
            payload["subagent_profile_id"] = self.subagent_profile_id
        if self.wire_api:
            payload["wire_api"] = self.wire_api
        if self.bearer_token:
            payload["bearer_token"] = self.bearer_token
        if self.extra:
            payload["extra"] = dict(self.extra)
        return payload


@dataclass(slots=True)
class ResolvedSdkConfig:
    """Runtime SDK settings after persisted values and environment fallback."""

    sdk_id: str
    enabled: bool = False
    api_key: str = ""
    model: str = ""
    reasoning_effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "enabled": self.enabled,
            "api_key": self.api_key,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "extra": dict(self.extra),
        }
        return payload


@dataclass(init=False, slots=True)
class ResolvedProviderConfig:
    """Runtime provider-profile settings used by TUI and benchmark sessions."""

    provider_id: str
    type: str
    enabled: bool
    api_key: str
    base_url: str
    model: str
    reasoning_effort: str | None
    subagent_profile_id: str | None
    wire_api: str
    bearer_token: str
    extra: dict[str, Any]

    def __init__(
        self,
        provider_id: str,
        type: str = "copilot",
        *,
        enabled: bool = False,
        api_key: str | None = "",
        base_url: str | None = "",
        model: str | None = "",
        reasoning_effort: str | None = None,
        subagent_profile_id: str | None = None,
        wire_api: str | None = "",
        bearer_token: str | None = "",
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.provider_id = provider_id
        self.type = type or "copilot"
        self.enabled = enabled
        self.api_key = api_key or ""
        self.base_url = base_url or ""
        self.model = model or ""
        self.reasoning_effort = reasoning_effort
        self.subagent_profile_id = subagent_profile_id
        self.wire_api = wire_api or ""
        self.bearer_token = bearer_token or ""
        self.extra = dict(extra or {})

    @property
    def provider_kind(self) -> str:
        return self.type

    @property
    def profile_id(self) -> str:
        return self.provider_id

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "provider_id": self.provider_id,
            "type": self.type,
            "enabled": self.enabled,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "subagent_profile_id": self.subagent_profile_id,
            "wire_api": self.wire_api,
            "bearer_token": self.bearer_token,
            "extra": dict(self.extra),
        }
        return payload


def _default_resolved_sdk_map() -> dict[str, ResolvedSdkConfig]:
    return {"copilot": ResolvedSdkConfig(sdk_id="copilot")}


def _default_resolved_provider_map() -> dict[str, ResolvedProviderConfig]:
    return {"default": ResolvedProviderConfig(provider_id="default", type="copilot")}


@dataclass(slots=True)
class ResolvedAppConfig:
    """Runtime app settings with environment fallback applied."""

    selected_sdk: str = "copilot"
    selected_provider: str = "default"
    verification_method: str = "aeneas"
    sdks: dict[str, ResolvedSdkConfig] = field(default_factory=_default_resolved_sdk_map)
    providers: dict[str, ResolvedProviderConfig] = field(default_factory=_default_resolved_provider_map)


@dataclass(slots=True)
class TuiSettings:
    """Persisted UI settings independent from environment fallback."""

    selected_sdk: str = "copilot"
    selected_provider: str = "default"
    verification_method: str = "aeneas"
    sdks: dict[str, SdkSettings] = field(default_factory=_default_sdk_map)
    providers: dict[str, ProviderSettings] = field(default_factory=_default_provider_map)

    def get_sdk(self, sdk_id: str) -> SdkSettings:
        if sdk_id not in self.sdks:
            self.sdks[sdk_id] = SdkSettings()
        return self.sdks[sdk_id]

    def get_provider(self, provider_id: str) -> ProviderSettings:
        if provider_id not in self.providers:
            provider_type = "copilot" if provider_id == "default" else provider_id
            self.providers[provider_id] = ProviderSettings(type=provider_type)
        return self.providers[provider_id]

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_sdk": self.selected_sdk,
            "selected_provider": self.selected_provider,
            "verification_method": self.verification_method,
            "sdks": {sdk_id: sdk.to_dict() for sdk_id, sdk in self.sdks.items()},
            "providers": {
                provider_id: provider.to_dict()
                for provider_id, provider in self.providers.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TuiSettings":
        settings = cls()
        settings.sdks = {}
        settings.providers = {}
        if not isinstance(data, dict):
            return settings

        selected_sdk = data.get("selected_sdk")
        if isinstance(selected_sdk, str) and selected_sdk:
            settings.selected_sdk = selected_sdk

        selected_provider = data.get("selected_provider")
        if isinstance(selected_provider, str) and selected_provider:
            settings.selected_provider = selected_provider
        elif isinstance(selected_sdk, str) and selected_sdk:
            settings.selected_provider = "default" if selected_sdk == "copilot" else selected_sdk

        verification_method = data.get("verification_method")
        if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
            settings.verification_method = verification_method

        raw_sdks = data.get("sdks")
        if isinstance(raw_sdks, dict):
            for sdk_id, sdk_payload in raw_sdks.items():
                if not isinstance(sdk_id, str) or not sdk_id:
                    continue
                settings.sdks[sdk_id] = SdkSettings.from_dict(sdk_payload)

        raw_providers = data.get("providers")
        if isinstance(raw_providers, dict):
            for provider_id, provider_payload in raw_providers.items():
                if not isinstance(provider_id, str) or not provider_id:
                    continue
                provider = ProviderSettings.from_dict(provider_payload)
                settings.providers[provider_id] = provider

        return settings






