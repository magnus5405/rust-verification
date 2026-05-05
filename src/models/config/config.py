"""Backward-compatible configuration helpers backed by the new TUI settings layer."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional
import urllib.request

from urllib.request import Request, urlopen

from src.tui.models import ResolvedProviderConfig
from src.tui.settings import (
    DEFAULT_PROVIDER_ID,
    flatten_settings,
    load_settings,
    save_settings,
    update_sdk_settings,
)

if TYPE_CHECKING:
    from src.models.model_interface import SDKClientKind

class WireApiKind(Enum):
    COMPLETIONS = "completions"
    RESPONSES = "responses"

class SDKProviderKind(Enum):
    COPILOT = "copilot"
    GITHUB_COPILOT = "github-copilot"
    OLLAMA = "ollama"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai-compatible"

class SettingsManager():
    """Helper for loading and saving settings with legacy compatibility."""
    REPO_ROOT = Path(__file__).parent.parent.parent.parent
    MODEL_CONFIG_PATH = REPO_ROOT / ".project-config" / "model_config.json"

    @classmethod
    def get_github_token(cls) -> str:
        env_token = os.environ.get("GITHUB_TOKEN", "")
        if env_token:
            return env_token

        raise EnvironmentError(
            "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
    )

    @classmethod
    def get_github_user(cls) -> Optional[str]:
        token = cls.get_github_token()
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

    @classmethod
    def load_model_configurations(
        cls
    ) -> list[ModelConfiguration]:
        """Load model configurations from JSON list at .project-config/model_config.json."""
        config_path = cls.MODEL_CONFIG_PATH
        if not config_path.is_file():
            raise FileNotFoundError(f"Model configuration file not found at {config_path}")
        try:
            payload = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise ValueError(f"Failed to read or parse model configuration file at {config_path}")
        
        if not isinstance(payload, list):
            raise ValueError("Invalid model configuration format: expected a JSON list")
    

        configs: list[ModelConfiguration] = []
        for item in payload:
            config = cls._model_configuration_from_payload(item)
            configs.append(config)

        return configs

    @classmethod
    def save_model_configurations(
        cls,
        configurations: list[ModelConfiguration],
        path: Path | None = None,
    ) -> None:
        """Persist model configurations as a JSON list.

        Each entry maps directly to ModelConfiguration constructor parameters.
        """
        config_path = path or cls.MODEL_CONFIG_PATH
        config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [cls._model_configuration_to_payload(item) for item in configurations]
        config_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def _model_configuration_from_payload(cls, payload: Any) -> ModelConfiguration:
        if not isinstance(payload, dict):
            raise ValueError("Invalid model configuration entry: expected a JSON object")
        
        model_name = payload.get("model_name")
        if not isinstance(model_name, str):
            raise ValueError("Missing model_name in configuration")
        
        provider = payload.get("provider")
        if not isinstance(provider, dict):
            raise ValueError("Invalid or missing provider configuration in model configuration")
        
        provider_id = provider.get("provider_id")
        if not isinstance(provider_id, str):
            raise ValueError("Missing provider_id in provider configuration")
        
        wire_api_raw = provider.get("wire_api")
        if wire_api_raw is not None and isinstance(wire_api_raw, str):
            try:
                wire_api = WireApiKind(wire_api_raw)
            except ValueError:
                wire_api = None
        else:
            wire_api = None

        provider_kind_raw = provider.get("provider_kind")
        if provider_kind_raw is not None and isinstance(provider_kind_raw, str):
            try:
                provider_kind = SDKProviderKind(provider_kind_raw)
            except ValueError:
                provider_kind = SDKProviderKind.COPILOT
        else:
            provider_kind = SDKProviderKind.COPILOT

        api_key_raw = provider.get("api_key")
        api_key = cls._optional_str(api_key_raw)

        base_url_raw = provider.get("base_url")
        base_url = cls._optional_str(base_url_raw)

        provider = ProviderConfig(
            provider_id=provider_id,
            provider_kind=provider_kind,
            wire_api=wire_api,
            api_key=api_key,
            base_url=base_url,
        )

        client_id_raw = payload.get("client_id")
        client_id = cls._parse_client_id(client_id_raw)

        reasoning_effort = payload.get("reasoning_effort")
        reasoning_effort = cls._optional_str(reasoning_effort)

        return ModelConfiguration(
            model_name=model_name,
            provider=provider,
            client_id=client_id,
            reasoning_effort=reasoning_effort,
        )

    @classmethod
    def _model_configuration_to_payload(
        cls,
        configuration: ModelConfiguration,
    ) -> dict[str, Any]:
        from src.models.model_interface import normalize_sdk_client_id

        return {
            "model_name": configuration.model_name,
            "provider": configuration.provider.to_dict(),
            "client_id": normalize_sdk_client_id(configuration.client_id),
            "reasoning_effort": configuration.reasoning_effort,
        }

    
    @classmethod
    def _optional_str(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str) and value:
            return value
        if isinstance(value, str):
            return ""
        return str(value)


    @classmethod
    def _parse_client_id(cls, value: Any) -> SDKClientKind:
        from src.models.model_interface import SDKClientKind as _SDKClientKind

        if isinstance(value, _SDKClientKind):
            return value
        if isinstance(value, str):
            try:
                return _SDKClientKind(value)
            except ValueError:
                return _SDKClientKind.COPILOT_CLIENT
        return _SDKClientKind.COPILOT_CLIENT

    
    



@dataclass(slots=True)
class ProviderConfig:
    """Provider settings used to load models"""
    provider_id: str
    provider_kind: SDKProviderKind
    wire_api: Optional[WireApiKind]
    api_key: Optional[str]
    base_url: Optional[str]

    @property
    def type(self) -> str:
        return self.provider_kind.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "provider_kind": self.provider_kind.value,
            "wire_api": self.wire_api.value if self.wire_api else None,
            "api_key": self.api_key,
            "base_url": self.base_url,
        }

@dataclass
class ModelConfiguration:
    model_name: str
    provider: ProviderConfig | ResolvedProviderConfig
    client_id: SDKClientKind | str
    reasoning_effort: Optional[str] = None

    @property
    def profile_id(self) -> str:
        return self.provider.provider_id



CONFIG_PATH = Path(__file__).with_name("config.yaml")


def load_config() -> dict[str, Any]:
    """Return legacy flat config keys backed by the shared TUI settings store."""

    settings = load_settings(legacy_path=CONFIG_PATH)
    return flatten_settings(settings)


def save_config(model: str, reasoning_effort: str | None = None) -> None:
    """Persist Copilot model preferences through the shared TUI settings store."""

    settings = load_settings(legacy_path=CONFIG_PATH)
    updated = update_sdk_settings(
        "copilot",
        model=model,
        reasoning_effort=reasoning_effort,
        selected_sdk="copilot",
        settings=settings,
    )
    updated.selected_provider = DEFAULT_PROVIDER_ID
    save_settings(updated)


def _fetch_github_user(token: str) -> str | None:
    """Fetch the GitHub login associated with *token*, returning None on failure."""

    request = Request(
        "https://api.github.com/user",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data: dict[str, Any] = json.loads(response.read())
    except Exception:
        return None
    login = data.get("login")
    return login if isinstance(login, str) else None




__all__ = [
    "CONFIG_PATH",
    "ModelConfiguration",
    "ProviderConfig",
    "ResolvedProviderConfig",
    "SDKProviderKind",
    "SettingsManager",
    "WireApiKind",
    "_fetch_github_user",
    "load_config",
    "save_config",
]
