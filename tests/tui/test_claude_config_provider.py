from __future__ import annotations

import pytest

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

from src.models.model_interface import ConfigSessionEventKind
from src.tui.config.services.auth import AnthropicConfigModelProvider
from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry


class FakeClaudeClient:
    def __init__(self) -> None:
        self.options = None
        self.connected = 0
        self.disconnected = 0
        self.models: list[str | None] = []
        self.queries: list[tuple[str, str]] = []
        self.messages: list[object] = []

    async def connect(self, prompt=None) -> None:
        del prompt
        self.connected += 1

    async def disconnect(self) -> None:
        self.disconnected += 1

    async def set_model(self, model: str | None = None) -> None:
        self.models.append(model)

    async def query(self, prompt: str, session_id: str = "default") -> None:
        self.queries.append((prompt, session_id))

    async def receive_response(self):
        for message in self.messages:
            yield message


@pytest.mark.asyncio
async def test_anthropic_provider_connects_and_chats() -> None:
    client = FakeClaudeClient()
    provider = AnthropicConfigModelProvider("claude", client, "test-key")

    await provider.start()

    assert client.connected == 1
    assert client.options is not None
    assert client.options.env["ANTHROPIC_API_KEY"] == "test-key"
    assert client.options.permission_mode == "plan"
    assert client.options.include_partial_messages is True

    client.messages = [
        AssistantMessage(content=[TextBlock(text="Hello from Claude")], model="sonnet"),
        ResultMessage(
            subtype="success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=False,
            num_turns=1,
            session_id="default",
            usage={"input_tokens": 3, "output_tokens": 5},
        ),
    ]

    session = await provider.create_chat_session("sonnet")
    events = []
    session.on_event(events.append)
    await session.send_and_wait("hi")

    assert client.models == ["sonnet"]
    assert client.queries == [("hi", "default")]
    assert [event.kind for event in events] == [
        ConfigSessionEventKind.MESSAGE_DELTA,
        ConfigSessionEventKind.USAGE,
        ConfigSessionEventKind.IDLE,
    ]
    assert events[0].delta_content == "Hello from Claude"
    assert events[1].input_tokens == 3
    assert events[1].output_tokens == 5

    await provider.stop()
    assert client.disconnected == 1


def test_registry_builds_anthropic_provider_without_sdk_adapter(monkeypatch) -> None:
    class FakeLoader:
        def __init__(self, logger):
            del logger

        def get_clients(self):
            return {}

    monkeypatch.setattr("src.tui.config.services.sdk_registry.ClientLoader", FakeLoader)
    registry = AgentConfigProviderRegistry()

    provider = registry.create_provider("claude")

    assert isinstance(provider, AnthropicConfigModelProvider)
