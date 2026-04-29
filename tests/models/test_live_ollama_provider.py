from __future__ import annotations

import os
from typing import Any, cast

import pytest
from pydantic import BaseModel

from src.models.adapters import _CopilotClientAdapterImpl
from src.models.model_interface import (
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.models.provider_profiles import copilot_provider_config_for_provider
from src.models.sdk.copilot import CopilotClientImpl
from src.models.tools import ToolDef
from src.tui.config.services.provider_models import discover_ollama_models
from src.tui.models import ResolvedProviderConfig

pytestmark = pytest.mark.live_ollama

OLLAMA_BASE_URL = "http://100.90.196.94:11434"
OLLAMA_MODEL = "gpt-oss:20b"


def _skip_unless_enabled() -> None:
    if os.environ.get("RUN_LIVE_OLLAMA") != "1":
        pytest.skip("set RUN_LIVE_OLLAMA=1 to run live Ollama integration tests")


def _ollama_provider() -> ResolvedProviderConfig:
    return ResolvedProviderConfig(
        provider_id="ollama",
        type="ollama",
        base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL),
        model=os.environ.get("OLLAMA_MODEL", OLLAMA_MODEL),
        wire_api="completions",
    )


class AllowAllRequestHandler(ToolRequestHandler):
    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        return result


class EchoArgs(BaseModel):
    text: str


async def echo_tool(text: str) -> dict[str, str]:
    return {"echo": text}


def test_live_ollama_discovers_tool_capable_gpt_oss() -> None:
    _skip_unless_enabled()

    models = discover_ollama_models(_ollama_provider().base_url)

    assert OLLAMA_MODEL in {model.id for model in models}


@pytest.mark.asyncio
async def test_live_ollama_creates_copilot_sdk_session_and_streams_chat() -> None:
    _skip_unless_enabled()
    if not os.environ.get("GITHUB_TOKEN"):
        pytest.skip("GITHUB_TOKEN is required because custom providers still use Copilot SDK")

    provider = _ollama_provider()
    client = CopilotClientImpl(model_name=provider.model)
    adapter = _CopilotClientAdapterImpl(client, logger=lambda _msg: None)
    session = None
    try:
        session = await adapter.create_session(
            SessionConfiguration(
                client="copilot",
                provider_id=provider.provider_id,
                provider_config=copilot_provider_config_for_provider(provider),
                model=provider.model,
                streaming=True,
                permission_handler=AllowAllRequestHandler(),
            )
        )
        seen: list[Any] = []
        session.on(seen.append)
        await session.send_and_wait({"prompt": "Reply with the single word ok.", "timeout": 120})
        assert getattr(session, "session_id", "")
        assert seen
    finally:
        await adapter.stop()


@pytest.mark.asyncio
async def test_live_ollama_session_accepts_custom_tools_mcp_and_skills_shape() -> None:
    _skip_unless_enabled()
    if not os.environ.get("GITHUB_TOKEN"):
        pytest.skip("GITHUB_TOKEN is required because custom providers still use Copilot SDK")

    provider = _ollama_provider()
    client = CopilotClientImpl(model_name=provider.model)
    adapter = _CopilotClientAdapterImpl(client, logger=lambda _msg: None)
    tool = ToolDef(
        name="echo_tool",
        description="Echo text back to the caller.",
        runtime=cast(Any, None),
        callable=echo_tool,
        paramtypes=EchoArgs,
    )
    try:
        session = await adapter.create_session(
            SessionConfiguration(
                client="copilot",
                provider_id=provider.provider_id,
                provider_config=copilot_provider_config_for_provider(provider),
                model=provider.model,
                streaming=True,
                tools=[tool],
                mcp_servers={},
                skill_directories=[],
                permission_handler=AllowAllRequestHandler(),
            )
        )
        assert getattr(session, "session_id", "")
    finally:
        await adapter.stop()
