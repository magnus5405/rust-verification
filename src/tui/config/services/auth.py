"""SDK-backed auth and quick-chat providers used by the config TUI."""

# mypy: ignore-errors
from __future__ import annotations

from typing import Callable

from src.models.config.config import SettingsManager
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
from src.models.provider_profiles import copilot_provider_config_for_provider, normalize_provider_type
from src.tui.config.services.provider_models import discover_provider_models
from src.tui.models import ResolvedProviderConfig


def _validate_provider_credentials(provider: ResolvedProviderConfig) -> None:
    """Validate that required credentials are configured for the provider type.
    
    Raises EnvironmentError if required credentials are missing.
    """
    provider_type = normalize_provider_type(provider.type)
    
    if provider_type == "copilot":
        if not provider.api_key:
            raise EnvironmentError(
                "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
            )
    elif provider_type == "openai":
        if not provider.api_key:
            raise EnvironmentError(
                "OpenAI API key is required. Add it in the Configuration screen or set OPENAI_API_KEY environment variable."
            )
    elif provider_type == "anthropic":
        if not provider.api_key:
            raise EnvironmentError(
                "Anthropic API key is required. Add it in the Configuration screen or set ANTHROPIC_API_KEY environment variable."
            )
    # ollama and openai-compatible don't require API keys (just need endpoint/base_url)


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
        await self._sdk_session.send_and_wait({"prompt": prompt, "timeout": 120.0})


class SdkConfigModelProvider(ConfigModelInterface):
    """Copilot SDK-backed provider profile used by the configuration screen."""

    def __init__(
        self,
        sdk_id: str,
        client: SDKClient,
        *,
        provider_id: str,
        provider: ResolvedProviderConfig,
    ) -> None:
        self._sdk_id = sdk_id
        self._client = client
        self._provider_id = provider_id
        self._provider = provider
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        # Only start the Copilot SDK client for Copilot provider type
        # For custom providers (Ollama, OpenAI, etc.), the client doesn't need to be started
        provider_type = normalize_provider_type(self._provider.type)
        if provider_type == "copilot":
            await self._client.start()
        self._started = True

    async def stop(self) -> None:
        try:
            await self._client.stop_session()
        except Exception:
            pass
        provider_type = normalize_provider_type(self._provider.type)
        if provider_type == "copilot":
            await self._client.stop()
        self._started = False

    async def get_authenticated_user(self) -> str | None:
        provider_type = normalize_provider_type(self._provider.type)
        if provider_type != "copilot":
            return None
        if not self._started:
            await self.start()
        user = await self._client.get_authenticated_user()
        if user:
            return user
        return SettingsManager.get_github_user()

    async def list_models(self) -> list[ModelSelectionOption]:
        # Validate provider credentials before attempting to list models
        _validate_provider_credentials(self._provider)
        
        provider_type = normalize_provider_type(self._provider.type)
        if provider_type == "copilot":
            if not self._started:
                await self.start()
            return await discover_provider_models(
                self._provider,
                hosted_model_discovery=self._client.list_models,
            )
        else:
            # For non-copilot providers, discover models without needing client startup
            return await discover_provider_models(
                self._provider,
                hosted_model_discovery=self._client.list_models,
            )

    async def create_chat_session(
        self,
        model_id: str,
        reasoning_effort: str | None = None,
    ) -> ConfigChatSessionInterface:
        provider_type = normalize_provider_type(self._provider.type)
        if provider_type == "copilot":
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
            provider_id=self._provider_id,
            provider_config=copilot_provider_config_for_provider(self._provider),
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
