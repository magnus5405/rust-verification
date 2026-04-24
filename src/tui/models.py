"""Typed models used by the Textual UI package."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _default_sdk_map() -> dict[str, "SdkSettings"]:
    return {
        "copilot": SdkSettings(),
        "opencode": SdkSettings(),
        "claude": SdkSettings(),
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
class TuiSettings:
    """Persisted UI settings independent from environment fallback."""

    selected_sdk: str = "copilot"
    verification_method: str = "aeneas"
    sdks: dict[str, SdkSettings] = field(default_factory=_default_sdk_map)

    def get_sdk(self, sdk_id: str) -> SdkSettings:
        if sdk_id not in self.sdks:
            self.sdks[sdk_id] = SdkSettings()
        return self.sdks[sdk_id]

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_sdk": self.selected_sdk,
            "verification_method": self.verification_method,
            "sdks": {sdk_id: sdk.to_dict() for sdk_id, sdk in self.sdks.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TuiSettings":
        settings = cls()
        settings.sdks = {}
        if not isinstance(data, dict):
            return settings

        selected_sdk = data.get("selected_sdk")
        if isinstance(selected_sdk, str) and selected_sdk:
            settings.selected_sdk = selected_sdk

        verification_method = data.get("verification_method")
        if isinstance(verification_method, str) and verification_method in {"hax", "aeneas"}:
            settings.verification_method = verification_method

        raw_sdks = data.get("sdks")
        if isinstance(raw_sdks, dict):
            for sdk_id, sdk_payload in raw_sdks.items():
                if not isinstance(sdk_id, str) or not sdk_id:
                    continue
                settings.sdks[sdk_id] = SdkSettings.from_dict(sdk_payload)

        return settings


@dataclass(slots=True)
class ResolvedSdkConfig:
    """Runtime settings for a single SDK after fallback resolution."""

    sdk_id: str
    enabled: bool = False
    api_key: str = ""
    model: str = ""
    reasoning_effort: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ResolvedAppConfig:
    """Runtime application settings after persisted and env fallback resolution."""

    selected_sdk: str = "copilot"
    verification_method: str = "aeneas"
    sdks: dict[str, ResolvedSdkConfig] = field(default_factory=dict)

    @property
    def active_sdk(self) -> ResolvedSdkConfig:
        if self.selected_sdk not in self.sdks:
            self.sdks[self.selected_sdk] = ResolvedSdkConfig(sdk_id=self.selected_sdk)
        return self.sdks[self.selected_sdk]
