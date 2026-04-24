"""SDK-backed auth and quick-chat providers used by the config TUI."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.request
from typing import Any, Callable
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage, StreamEvent
from src.tui.settings import resolve_runtime_settings

from src.models.model_interface import (
    ConfigChatSessionEvent,
    ConfigChatSessionInterface,
    ConfigModelInterface,
    ConfigSessionEventKind,
    ModelSelectionOption,
    SDKClient,
    SDKSession,
    SDKSessionEvent,
    SDKSessionEventType,
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)



AVAILABLE_MODELS : list[ModelSelectionOption] = [
    ModelSelectionOption(id="default", name="Claude Code Default"),
    ModelSelectionOption(id="sonnet", name="Claude Sonnet"),
    ModelSelectionOption(id="opus", name="Claude Opus"),
    ModelSelectionOption(id="haiku", name="Claude Haiku"),
    ModelSelectionOption(id="sonnet[1m]", name="Claude Sonnet (1M Context)"),
    ModelSelectionOption(id="opusplan", name="Claude Opus Plan"),
]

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
    if sdk_id == "claude":
        raise EnvironmentError(
            "ANTHROPIC_API_KEY not set. Please add it to the .env file"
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


class _AllowAllToolRequestHandler(ToolRequestHandler):
    """Permissive handler used for config-screen validation chats."""

    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        result.rules = []
        result.feedback = ""
        result.message = ""
        result.path = "/"
        return result

class AnthropicConfigModelProvider(ConfigModelInterface):
    """Config provider for Anthropic Claude SDK, which requires special handling to surface server metadata."""

    def __init__(self, sdk_id: str, client: ClaudeSDKClient, api_key: str) -> None:
        self._sdk_id = sdk_id
        self._client = client
        self._api_key = api_key
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        options = ClaudeAgentOptions(api_key=self._api_key)

class AnthropicConfigChatSession(ConfigChatSessionInterface):
    def __init__(self, sdk_session: SDKSession):
        pass

class _SdkConfigChatSession(ConfigChatSessionInterface):
    """Adapter from generic SDK session events to config-screen events."""

    def __init__(self, sdk_session: SDKSession):
        self._sdk_session = sdk_session

    def on_event(self, handler: Callable[[ConfigChatSessionEvent], None]) -> None:
        def _on_sdk_event(event: SDKSessionEvent) -> None:
            if event.type == SDKSessionEventType.ASSISTANT_USAGE:
                handler(
                    ConfigChatSessionEvent(
                        kind=ConfigSessionEventKind.USAGE,
                        input_tokens=int(getattr(event.data, "input_tokens", 0)),
                        output_tokens=int(getattr(event.data, "output_tokens", 0)),
                    )
                )
                return
            if event.type == SDKSessionEventType.ASSISTANT_MESSAGE_DELTA:
                handler(
                    ConfigChatSessionEvent(
                        kind=ConfigSessionEventKind.MESSAGE_DELTA,
                        delta_content=str(getattr(event.data, "delta_content", "")),
                    )
                )
                return
            if event.type == SDKSessionEventType.SESSION_IDLE:
                handler(ConfigChatSessionEvent(kind=ConfigSessionEventKind.IDLE))

        self._sdk_session.on(_on_sdk_event)

    async def send_and_wait(self, prompt: str) -> None:
        await self._sdk_session.send_and_wait({"prompt": prompt, "timeout": 30.0})


class SdkConfigModelProvider(ConfigModelInterface):
    """SDK-agnostic provider used by the configuration screen."""

    def __init__(self, sdk_id: str, client: SDKClient) -> None:
        self._sdk_id = sdk_id
        self._client = client
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        await self._client.start()
        self._started = True

    async def stop(self) -> None:
        try:
            await self._client.stop_session()
        except Exception:
            pass
        await self._client.stop()
        self._started = False

    async def get_authenticated_user(self) -> str | None:
        if not self._started:
            await self.start()
        user = await self._client.get_authenticated_user()
        if user:
            return user
        if self._sdk_id == "copilot":
            return _fetch_github_user(_get_sdk_api_key("copilot"))
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        if not self._started:
            await self.start()
        return await self._client.list_models()

    async def create_chat_session(
        self,
        model_id: str,
        reasoning_effort: str | None = None,
    ) -> ConfigChatSessionInterface:
        if not self._started:
            await self.start()
        if self._client.get_session() is not None:
            await self._client.stop_session()
        session_cfg = SessionConfiguration(
            client=self._sdk_id,
            model=model_id,
            streaming=True,
            permission_handler=_AllowAllToolRequestHandler(),
            reasoning_effort=reasoning_effort or "",
        )
        session = await self._client.create_session(session_cfg)
        if session is None:
            session = self._client.get_session()
        if session is None:
            raise RuntimeError(f"{self._sdk_id} did not return a chat session.")
        return _SdkConfigChatSession(session)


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
