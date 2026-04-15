"""SDK-backed auth and quick-chat providers used by the config TUI."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Callable

from copilot import CopilotClient as SdkClient
from copilot import PermissionHandler
from copilot.generated.session_events import SessionEventType

from src.models.model_interface import (
    ConfigChatSessionEvent,
    ConfigChatSessionInterface,
    ConfigModelInterface,
    ConfigSessionEventKind,
    ModelSelectionOption,
)
from src.tui.settings import resolve_runtime_settings


def _get_sdk_api_key(sdk_id: str) -> str:
    """Resolve an SDK token from persistent settings or environment fallback."""

    resolved = resolve_runtime_settings()
    token = resolved.sdks.get(sdk_id, None)
    if token and token.api_key:
        return token.api_key
    if sdk_id == "copilot":
        raise EnvironmentError(
            "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
        )
    raise EnvironmentError(f"{sdk_id} credentials are not configured.")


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
    """Adapter from Copilot SDK events to config-screen events."""

    def __init__(self, sdk_session: Any):
        self._sdk_session = sdk_session

    def on_event(self, handler: Callable[[ConfigChatSessionEvent], None]) -> None:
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
        await self._sdk_session.send_and_wait({"prompt": prompt})


class CopilotConfigModelProvider(ConfigModelInterface):
    """Copilot-backed provider used by the configuration screen."""

    def __init__(self) -> None:
        self._sdk: SdkClient | None = None
        self._started = False
        self._token: str | None = None
        self._auth_login: str | None = None

    async def start(self) -> None:
        if self._started:
            return
        self._token = _get_sdk_api_key("copilot")
        self._sdk = SdkClient(
            {
                "use_logged_in_user": False,
                "github_token": self._token,
            }
        )
        await self._sdk.start()
        auth = await self._sdk.get_auth_status()
        if not auth.isAuthenticated:
            raise RuntimeError("Copilot authentication failed. Check the saved token.")
        self._auth_login = auth.login if isinstance(auth.login, str) else None
        self._started = True

    async def stop(self) -> None:
        if self._sdk is not None:
            try:
                await self._sdk.stop()
            except Exception:
                pass
        self._sdk = None
        self._started = False

    async def get_authenticated_user(self) -> str | None:
        if not self._started:
            await self.start()
        if self._auth_login:
            return self._auth_login
        if self._token:
            return _fetch_github_user(self._token)
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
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


class UnavailableConfigModelProvider(ConfigModelInterface):
    """Placeholder provider for SDKs not fully wired into the config screen yet."""

    def __init__(self, message: str) -> None:
        self._message = message

    async def start(self) -> None:
        raise RuntimeError(self._message)

    async def stop(self) -> None:
        return None

    async def get_authenticated_user(self) -> str | None:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return []

    async def create_chat_session(
        self,
        model_id: str,
        reasoning_effort: str | None = None,
    ) -> ConfigChatSessionInterface:
        raise RuntimeError(self._message)

