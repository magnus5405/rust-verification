"""SDK-backed auth and quick-chat providers used by the config TUI."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Callable
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    StreamEvent,
    TextBlock,
)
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


AVAILABLE_MODELS: list[ModelSelectionOption] = [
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
        raise EnvironmentError("ANTHROPIC_API_KEY not set. Please add it to the .env file")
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


def get_input_tokens(message: ResultMessage) -> int:
    usage = message.usage
    if not isinstance(usage, dict):
        return 0
    input_token_count = int(usage.get("input_tokens", 0))
    return int(input_token_count)


def get_output_tokens(message: ResultMessage) -> int:
    usage = message.usage
    if not isinstance(usage, dict):
        return 0
    output_token_count = int(usage.get("output_tokens", 0))
    return int(output_token_count)


def get_stream_event_data(event: StreamEvent) -> str:
    event_data = event.event if isinstance(event.event, dict) else {}
    event_type = event_data.get("type")
    raw_delta = event_data.get("delta")

    if not isinstance(raw_delta, dict):
        return ""

    delta = raw_delta
    delta_type = delta.get("type")
    delta_text = delta.get("text")

    if event_type != "content_block_delta":
        return ""

    if delta_type != "text_delta":
        return ""

    if not isinstance(delta_text, str):
        return ""

    return delta_text


def extract_assistant_text(message: AssistantMessage) -> str:
    text_blocks: list[str] = []
    for block in message.content:
        if isinstance(block, TextBlock) and block.text:
            text_blocks.append(block.text)
    result = "".join(text_blocks)
    return result


class AnthropicConfigModelProvider(ConfigModelInterface):
    """Minimal Claude SDK provider for config-time model validation chats."""

    def __init__(
        self,
        sdk_id: str = "claude",
        client: ClaudeSDKClient | None = None,
    ) -> None:
        self.sdk_id = sdk_id
        self.client = client
        self.started = False
        self.stopped = False

    async def start(self) -> None:
        if self.started:
            return
        api_key = _get_sdk_api_key(self.sdk_id)
        api_key_from_env = {"ANTHROPIC_API_KEY": api_key}
        options = ClaudeAgentOptions(
            env=api_key_from_env,
            include_partial_messages=True,
            permission_mode="plan",
        )

        if self.client is None:
            self.client = ClaudeSDKClient(options=options)
        else:
            self.client.options = options
        await self.client.connect()
        self.started = True

    async def stop(self) -> None:
        if self.client is not None:
            await self.client.disconnect()
        self.started = False
        self.stopped = True

    async def get_authenticated_user(self) -> str | None:
        return None

    async def list_models(self) -> list[ModelSelectionOption]:
        return AVAILABLE_MODELS  # documentated states that this are the only available models, and the SDK does not provide a way to list them programmatically

    async def create_chat_session(
        self,
        model_id: str,  # i am also not sure what to do with this either
        reasoning_effort: str | None = None,  # I am not sure what to do with reasoning_effort
    ) -> ConfigChatSessionInterface:
        if not self.started:
            await self.start()
        return AnthropicConfigChatSession(self.client)


class AnthropicConfigChatSession(ConfigChatSessionInterface):
    """Config-session adapter for the Claude SDK streaming client."""

    def __init__(self, client: ClaudeSDKClient):
        self.client = client
        self.handlers: list[Callable[[ConfigChatSessionEvent], None]] = []

    def on_event(self, handler: Callable[[ConfigChatSessionEvent], None]) -> None:
        self.handlers.append(handler)

    def emit(self, event: ConfigChatSessionEvent) -> None:
        for handler in list(self.handlers):
            handler(event)

    def emit_delta(self, content: str) -> None:
        self.emit(
            ConfigChatSessionEvent(
                kind=ConfigSessionEventKind.MESSAGE_DELTA,
                delta_content=content,
            )
        )

    def emit_usage(self, message: ResultMessage) -> None:
        self.emit(
            ConfigChatSessionEvent(
                kind=ConfigSessionEventKind.USAGE,
                input_tokens=get_input_tokens(message),
                output_tokens=get_output_tokens(message),
            )
        )

    async def send_and_wait(self, prompt: str) -> None:
        await self.client.query(prompt)
        emitted_partial_text = False

        async for message in self.client.receive_response():
            if isinstance(message, StreamEvent):
                if delta := get_stream_event_data(message):
                    self.emit_delta(delta)
                    emitted_partial_text = True

            elif isinstance(message, AssistantMessage) and not emitted_partial_text:
                if content := extract_assistant_text(message):
                    self.emit_delta(content)

            elif isinstance(message, ResultMessage):
                self.emit_usage(message)
                self.emit(ConfigChatSessionEvent(kind=ConfigSessionEventKind.IDLE))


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
