"""Backward-compatible configuration helpers backed by the new TUI settings layer."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
from typing import Any, Optional
import urllib.request

from urllib.request import Request, urlopen

from src.utils.client_id import SDKClientKind, normalize_sdk_client_id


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
    DEFAULT_MODEL_PROFILE_ID = "default"
    DEFAULT_COPILOT_MODEL_NAME = "auto"

    @classmethod
    def get_github_token(cls) -> str:
        env_token = os.environ.get("GITHUB_TOKEN", "")
        if env_token:
            return env_token

        raise EnvironmentError(
            "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
    )

    @classmethod
    def get_github_user(cls, token: Optional[str] = None) -> Optional[str]:
        token = token or cls.get_github_token()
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
    def resolve_profile_model_config(
        cls,
        profile_id: ModelProfileId,
    ) -> Optional[ModelProfile]:
        """Helper to resolve a model profile from settings by ID, returning None if not found."""
        profiles = cls.ensure_model_profiles()
        for profile in profiles:
            if profile.profile_id == profile_id:
                return profile
        return None

    @classmethod
    def default_model_profile(cls) -> ModelProfile:
        """Return the fallback GitHub Copilot profile used for empty profile stores."""

        return ModelProfile(
            profile_id=cls.DEFAULT_MODEL_PROFILE_ID,
            main_model=ModelConfiguration(
                model_name=cls.DEFAULT_COPILOT_MODEL_NAME,
                provider=ProviderConfig(
                    provider_id=cls.DEFAULT_MODEL_PROFILE_ID,
                    provider_kind=SDKProviderKind.COPILOT,
                    wire_api=None,
                    api_key=None,
                    base_url=None,
                ),
                client_id=SDKClientKind.COPILOT_CLIENT,
                reasoning_effort=None,
            ),
            subagent_model=None,
        )

    @classmethod
    def ensure_model_profiles(cls) -> list[ModelProfile]:
        """Load profiles, creating the default Copilot auto profile only when empty and GITHUB_TOKEN is available."""
        profiles = cls.load_model_profiles()
        if profiles:
            return profiles

        # Only create a default Copilot profile if GITHUB_TOKEN is available.
        # This allows users with only non-Copilot profiles (e.g., Ollama) to proceed without errors.
        github_token = os.environ.get("GITHUB_TOKEN", "")
        if not github_token:
            # No GITHUB_TOKEN available, so don't create the default Copilot profile.
            # Return empty list to allow alternative profile discovery (env vars, config UI, etc.)
            return []

        profiles = [cls.default_model_profile()]
        cls.save_model_profiles(profiles)
        return profiles

    @classmethod
    def is_default_auto_profile(cls, profile: ModelProfile) -> bool:
        """Return True for the generated default Copilot auto placeholder profile."""
        provider = profile.main_model.provider
        return (
            profile.profile_id == cls.DEFAULT_MODEL_PROFILE_ID
            and profile.main_model.model_name == cls.DEFAULT_COPILOT_MODEL_NAME
            and profile.main_model.reasoning_effort is None
            and provider.provider_id == cls.DEFAULT_MODEL_PROFILE_ID
            and provider.provider_kind in {SDKProviderKind.COPILOT, SDKProviderKind.GITHUB_COPILOT}
            and provider.api_key is None
            and provider.base_url is None
        )

    @classmethod
    def load_model_profiles(
        cls
    ) -> list[ModelProfile]:
        """Load model configurations from JSON list at .project-config/model_config.json."""
        config_path = cls.MODEL_CONFIG_PATH
        if not config_path.is_file():
            return []
        try:
            payload = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise ValueError(f"Failed to read or parse model configuration file at {config_path}")

        if not isinstance(payload, list):
            raise ValueError("Invalid model configuration format: expected a JSON list")


        configs: list[ModelProfile] = []
        for item in payload:
            config = cls._model_profile_from_payload(item)
            configs.append(config)

        return configs

    @classmethod
    def save_model_profiles(
        cls,
        profiles: list[ModelProfile],
        path: Path | None = None,
    ) -> None:
        """Persist model configurations as a JSON list.

        Each entry maps directly to ModelConfiguration constructor parameters.
        """
        config_path = path or cls.MODEL_CONFIG_PATH
        config_path.parent.mkdir(parents=True, exist_ok=True)





        payload = [cls._model_profile_to_json_payload(item) for item in profiles]
        config_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def _model_profile_from_payload(cls, payload: Any) -> ModelProfile:
        if not isinstance(payload, dict):
            raise ValueError("Invalid model profile entry: expected a JSON object")

        profile_id = payload.get("profile_id")
        if not isinstance(profile_id, str):
            raise ValueError("Missing or invalid profile_id in model profile")


        main_configuration = payload.get("main_model")
        if not isinstance(main_configuration, dict):
            raise ValueError("Missing or invalid main_model configuration in model profile")

        subagent_configuration: Optional[dict[str, Any]] = payload.get("subagent_model")
        if not isinstance(subagent_configuration, dict) and subagent_configuration is not None:
            raise ValueError("Invalid subagent_model configuration in model profile")

        main_model_config = cls._model_configuration_from_payload(main_configuration)
        if subagent_configuration is not None:
            subagent_model_config = cls._model_configuration_from_payload(subagent_configuration)
        else:
            subagent_model_config = None

        return ModelProfile(
            profile_id=profile_id,
            main_model=main_model_config,
            subagent_model=subagent_model_config,
        )


    @classmethod
    def _model_configuration_from_payload(cls, payload: dict[str, Any]) -> ModelConfiguration:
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
            wire_api = WireApiKind(wire_api_raw)
        else:
            wire_api = None

        provider_kind: SDKProviderKind | None = None
        provider_kind_raw = provider.get("provider_kind")
        if isinstance(provider_kind_raw, str):
            try:
                provider_kind = SDKProviderKind(provider_kind_raw)
            except ValueError as exc:
                raise ValueError(
                    "Missing or invalid provider_kind in provider configuration"
                ) from exc

        if provider_kind is None:
            raise ValueError("Missing or invalid provider_kind in provider configuration")

        if provider_kind == SDKProviderKind.OPENAI_COMPATIBLE and not isinstance(wire_api, WireApiKind):
            raise ValueError("provider_kind 'openai-compatible' requires a valid wire_api in provider configuration")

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
    def _model_profile_to_json_payload(
        cls,
        configuration: ModelProfile,
    ) -> dict[str, Any]:


        main_configuration = configuration.main_model

        subagent_configuration = configuration.subagent_model

        main_configuration_payload: dict[str, Any] = {
            "model_name": main_configuration.model_name,
            "provider": main_configuration.provider.to_dict(),
            "client_id": normalize_sdk_client_id(main_configuration.client_id),
            "reasoning_effort": main_configuration.reasoning_effort,
        }

        if subagent_configuration is not None:
            subagent_configuration_payload: Optional[dict[str, Any]] = {
                "model_name": subagent_configuration.model_name,
                "provider": subagent_configuration.provider.to_dict(),
                "client_id": normalize_sdk_client_id(subagent_configuration.client_id),
                "reasoning_effort": subagent_configuration.reasoning_effort,
            }
        else:
            subagent_configuration_payload = None

        return {
            "profile_id": configuration.profile_id,
            "main_model": main_configuration_payload,
            "subagent_model": subagent_configuration_payload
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

        if isinstance(value, SDKClientKind):
            return value
        if isinstance(value, str):
            try:
                return SDKClientKind(value)
            except ValueError:
                return SDKClientKind.COPILOT_CLIENT
        return SDKClientKind.COPILOT_CLIENT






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

#Unique name for a defined model profile, used for selection and lookup.
ModelProfileId = str

@dataclass
class ModelProfile:
    #user-defined unique name for this model profile, defined in the settings UI when creating the profile
    profile_id: ModelProfileId
    main_model: ModelConfiguration
    subagent_model: Optional[ModelConfiguration] = None

@dataclass
class ModelConfiguration:
    model_name: str
    provider: ProviderConfig
    client_id: SDKClientKind
    reasoning_effort: Optional[str] = None

    @property
    def profile_id(self) -> str:
        return self.provider.provider_id



CONFIG_PATH = Path(__file__).with_name("config.yaml")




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
    "ModelProfile",
    "ModelProfileId",
    "ProviderConfig",
    "SDKProviderKind",
    "SettingsManager",
    "WireApiKind",
    "_fetch_github_user",
]
