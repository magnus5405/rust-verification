"""Configuration persistence and Copilot-backed config model provider."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Callable

import yaml
from copilot import CopilotClient as SdkClient
from copilot import PermissionHandler
from copilot.generated.session_events import SessionEventType

from src.models.model_interface import (
    ConfigChatSessionEvent,
    ConfigSessionEventKind,
    ConfigProviderRegistryInterface,
    ConfigChatSessionInterface,
    ConfigModelInterface,
    ModelSelectionOption,
    SdkSelectionOption,
)

def _default_config_path() -> Path:
    """Return the per-user config location for persisted SDK settings."""
    explicit = os.environ.get("RUST_VERIFICATION_CONFIG")
    if explicit:
        return Path(explicit).expanduser()

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        return Path(xdg_config_home).expanduser() / "rust-verification" / "config.yaml"

    return Path.home() / ".config" / "rust-verification" / "config.yaml"


# Path for local configuration file.
DEFAULT_CONFIG_PATH = _default_config_path()
CONFIG_PATH = DEFAULT_CONFIG_PATH
LEGACY_CONFIG_PATH = Path(__file__).parent / "config.yaml"


# Load environment variables from .env file to get GITHUB_TOKEN.
try:
    from dotenv import load_dotenv

    load_dotenv(str(Path(__file__).parent.parent.parent / ".env"))
except ImportError:
    pass


def load_config() -> dict[str, Any]:
    """Load SDK/model configuration from YAML with legacy-key migration."""
    source_paths = [CONFIG_PATH]
    if CONFIG_PATH == DEFAULT_CONFIG_PATH and CONFIG_PATH != LEGACY_CONFIG_PATH:
        source_paths.append(LEGACY_CONFIG_PATH)

    source_path = next((path for path in source_paths if path.exists()), None)
    if source_path is not None:
        try:
            with open(source_path, encoding="utf-8") as handle:
                data = yaml.safe_load(handle) or {}
        except (OSError, yaml.YAMLError):
            return {}
        if not isinstance(data, dict):
            return {}

        normalized: dict[str, Any] = {}

        # New schema
        selected_sdk = data.get("selected_sdk")
        if isinstance(selected_sdk, str) and selected_sdk:
            normalized["selected_sdk"] = selected_sdk

        copilot_model = data.get("copilot_model")
        if isinstance(copilot_model, str) and copilot_model:
            normalized["copilot_model"] = copilot_model

        copilot_reasoning_effort = data.get("copilot_reasoning_effort")
        if isinstance(copilot_reasoning_effort, str) and copilot_reasoning_effort:
            normalized["copilot_reasoning_effort"] = copilot_reasoning_effort

        opencode_model = data.get("opencode_model")
        if isinstance(opencode_model, str) and opencode_model:
            normalized["opencode_model"] = opencode_model
        verfication_method = data.get("verification_method")
        if isinstance(verfication_method, str) and verfication_method:
            normalized["verification_method"] = verfication_method

        # Legacy schema fallback
        legacy_sdk = data.get("sdk")
        legacy_model = data.get("model")
        legacy_reasoning = data.get("reasoning_effort")
        legacy_verification_method = data.get("verification_method")
        if "selected_sdk" not in normalized and isinstance(legacy_sdk, str) and legacy_sdk:
            normalized["selected_sdk"] = legacy_sdk
        if (
            "copilot_model" not in normalized
            and normalized.get("selected_sdk") == "copilot"
            and isinstance(legacy_model, str)
            and legacy_model
        ):
            normalized["copilot_model"] = legacy_model
        if (
            "copilot_reasoning_effort" not in normalized
            and isinstance(legacy_reasoning, str)
            and legacy_reasoning
        ):
            normalized["copilot_reasoning_effort"] = legacy_reasoning
        if "verification_method" not in normalized:
            if isinstance(legacy_verification_method, str) and legacy_verification_method in {
                "hax",
                "aeneas",
            }:
                normalized["verification_method"] = legacy_verification_method
            else:
                normalized["verification_method"] = "aeneas"
        return normalized
    return {}


def save_config(
    model_id: str,
    reasoning_effort: str | None = None,
    sdk_id: str = "copilot",
    verification_method: str = "aeneas",
) -> None:
    """Persist selected SDK and per-SDK model settings to YAML."""
    existing = load_config()
    cfg: dict[str, Any] = {
        "selected_sdk": sdk_id,
        "copilot_model": str(existing.get("copilot_model", "")),
        "opencode_model": str(existing.get("opencode_model", "")),
    }
    
    if(
        isinstance(verification_method, str)
        and verification_method in {"hax", "aeneas"}
    ):
        cfg["verification_method"] = verification_method
    elif isinstance(existing.get("verification_method"), str):
        cfg["verification_method"] = existing["verification_method"]

    if sdk_id == "copilot":
        cfg["copilot_model"] = model_id
        if isinstance(reasoning_effort, str) and reasoning_effort:
            cfg["copilot_reasoning_effort"] = reasoning_effort
        elif "copilot_reasoning_effort" in existing:
            cfg["copilot_reasoning_effort"] = existing["copilot_reasoning_effort"]
    elif sdk_id == "opencode":
        cfg["opencode_model"] = model_id
        if "copilot_reasoning_effort" in existing:
            cfg["copilot_reasoning_effort"] = existing["copilot_reasoning_effort"]
    elif "copilot_reasoning_effort" in existing:
        cfg["copilot_reasoning_effort"] = existing["copilot_reasoning_effort"]
    

    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as handle:
            yaml.safe_dump(cfg, handle, default_flow_style=False)
    except OSError:
        # Persisted user preferences should not crash the app in read-only containers.
        return


class AgentConfigProviderRegistry(ConfigProviderRegistryInterface):
    """Registry exposing available SDK-backed config providers."""

    _SDK_OPTIONS = [
        SdkSelectionOption(id="copilot", name="GitHub Copilot SDK"),
        SdkSelectionOption(id="opencode", name="OpenCode SDK"),
    ]

    def list_sdks(self) -> list[SdkSelectionOption]:
        """Return available SDK options for the configuration TUI."""
        return list(self._SDK_OPTIONS)

    def create_provider(self, sdk_id: str) -> ConfigModelInterface:
        """Create a config provider for the selected SDK."""
        if sdk_id == "copilot":
            return CopilotConfigModelProvider()
        raise NotImplementedError(f"Unsupported SDK: {sdk_id}")


def _get_github_token() -> str:
    """Resolve GITHUB_TOKEN from environment/.env."""
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise EnvironmentError("GITHUB_TOKEN not set. Add it to .env in the project root.")
    return token


def _fetch_github_user(token: str) -> str | None:
    """Fetch GitHub username using the token via REST API."""
    request = urllib.request.Request(
        "https://api.github.com/user",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data: dict[str, Any] = json.loads(response.read())
            login = data.get("login")
            return str(login) if isinstance(login, str) else None
    except Exception:
        return None


class _CopilotConfigChatSession(ConfigChatSessionInterface):
    """Adapter from SDK session events to SDK-neutral session events."""

    def __init__(self, sdk_session: Any):
        self._sdk_session = sdk_session

    def on_event(self, handler: Callable[[ConfigChatSessionEvent], None]) -> None:
        """Map SDK events into SDK-neutral events before forwarding."""

        def _on_sdk_event(event: Any) -> None:
            if event.type == SessionEventType.ASSISTANT_USAGE:
                handler(
                    ConfigChatSessionEvent(
                        kind=ConfigSessionEventKind.USAGE,
                        input_tokens=int(getattr(event.data, "input_tokens", 0)),
                        output_tokens=int(getattr(event.data, "output_tokens", 0)),
                    )
                )
                return
            if event.type == SessionEventType.ASSISTANT_MESSAGE_DELTA:
                handler(
                    ConfigChatSessionEvent(
                        kind=ConfigSessionEventKind.MESSAGE_DELTA,
                        delta_content=str(getattr(event.data, "delta_content", "")),
                    )
                )
                return
            if event.type == SessionEventType.SESSION_IDLE:
                handler(ConfigChatSessionEvent(kind=ConfigSessionEventKind.IDLE))

        self._sdk_session.on(_on_sdk_event)

    async def send_and_wait(self, prompt: str) -> None:
        """Forward prompt execution to the SDK session."""
        await self._sdk_session.send_and_wait({"prompt": prompt})


class CopilotConfigModelProvider(ConfigModelInterface):
    """SDK-backed provider used by the configuration TUI."""

    def __init__(self) -> None:
        self._sdk: SdkClient | None = None
        self._started = False
        self._token: str | None = None
        self._auth_login: str | None = None

    async def start(self) -> None:
        """Start SDK and authenticate once."""
        if self._started:
            return
        self._token = _get_github_token()
        self._sdk = SdkClient(
            {
                "use_logged_in_user": False,
                "github_token": self._token,
            }
        )
        await self._sdk.start()
        auth = await self._sdk.get_auth_status()
        if not auth.isAuthenticated:
            raise RuntimeError("Copilot authentication failed. Check GITHUB_TOKEN.")
        self._auth_login = auth.login if isinstance(auth.login, str) else None
        self._started = True

    async def stop(self) -> None:
        """Stop SDK process when active."""
        if self._sdk is not None:
            try:
                await self._sdk.stop()
            except Exception:
                pass
        self._sdk = None
        self._started = False

    async def get_authenticated_user(self) -> str | None:
        """Return auth login, falling back to GitHub API lookup."""
        if not self._started:
            await self.start()
        if self._auth_login:
            return self._auth_login
        if self._token:
            return _fetch_github_user(self._token)
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        """Return enabled model options from the SDK."""
        if not self._started:
            await self.start()
        assert self._sdk is not None
        models = await self._sdk.list_models()
        options: list[ModelSelectionOption] = []
        for model in models:
            policy = getattr(model, "policy", None)
            if policy and getattr(policy, "state", None) == "disabled":
                continue
            options.append(
                ModelSelectionOption(
                    id=str(getattr(model, "id", "")),
                    name=str(getattr(model, "name", "")),
                    supported_reasoning_efforts=list(
                        getattr(model, "supported_reasoning_efforts", []) or []
                    ),
                    default_reasoning_effort=getattr(model, "default_reasoning_effort", None),
                )
            )
        return options

    async def create_chat_session(
        self,
        model_id: str,
        reasoning_effort: str | None = None,
    ) -> ConfigChatSessionInterface:
        """Create an SDK session wrapped behind the config chat interface."""
        if not self._started:
            await self.start()
        assert self._sdk is not None
        session_cfg: dict[str, Any] = {
            "model": model_id,
            "streaming": True,
            "on_permission_request": PermissionHandler.approve_all,
        }
        if reasoning_effort:
            session_cfg["reasoning_effort"] = reasoning_effort
        session = await self._sdk.create_session(session_cfg)  # type: ignore[arg-type]
        return _CopilotConfigChatSession(session)
