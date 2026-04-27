"""Parameter-focused regression tests for the Copilot adapter boundary."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.adapters import _CopilotClientAdapterImpl
from src.models.model_interface import (
    SDKSession,
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.models.sdk.copilot import CopilotClientImpl


class AllowAllRequestHandler(ToolRequestHandler):
    """Minimal permission handler used to satisfy session construction."""

    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        return result


class RejectingSessionFactory:
    """Fake Copilot client implementation that validates adapter parameter names."""

    def __init__(self) -> None:
        self.model_name = "copilot-fake"
        self.config: dict[str, Any] = {}
        self.create_calls: list[dict[str, Any]] = []

    def get_token_usage(self) -> dict[str, int]:
        return {"input_tokens": 0, "output_tokens": 0}

    async def create_session(self, config: dict[str, Any]) -> SDKSession:
        self.create_calls.append(config)
        if "system_message" not in config:
            raise KeyError("system_message")
        if "config_dir" not in config:
            raise KeyError("config_dir")
        return cast(SDKSession, SimpleNamespace())


class ValidatingSdk:
    """Fake Copilot SDK that fails when MCP server parameters are malformed."""

    def __init__(self) -> None:
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.list_models = AsyncMock(return_value=[])
        self.get_auth_status = AsyncMock(return_value=MagicMock(isAuthenticated=True, login="ok"))
        self.create_session_calls: list[dict[str, Any]] = []

    async def create_session(self, **kwargs: Any) -> Any:
        self.create_session_calls.append(kwargs)
        mcp_servers = kwargs.get("mcp_servers", {})
        if isinstance(mcp_servers, dict):
            for server_config in mcp_servers.values():
                if not isinstance(server_config, dict):
                    raise TypeError("t.asString is not a function (query)")
                if not isinstance(server_config.get("args"), list):
                    raise TypeError("t.asString is not a function (query)")
        return SimpleNamespace()


@pytest.mark.asyncio
async def test_copilot_adapter_normalizes_prompt_and_config_directory_fields() -> None:
    """Adapter should translate legacy session fields into the client-facing contract."""
    fake_impl = RejectingSessionFactory()
    adapter = _CopilotClientAdapterImpl(cast(Any, fake_impl), permission_handler="allow-all")

    session_cfg = SessionConfiguration(
        permission_handler=AllowAllRequestHandler(),
        client="copilot",
        model="gpt-4",
        streaming=True,
        system_prompt="system prompt text",
        mcp_servers={
            "lean-lsp": {
                "tools": ["lean_goal"],
                "command": "uvx",
                "args": ["lean-lsp-mcp"],
            }
        },
    )
    session_cfg.set_config_directory(Path("/tmp/copilot-agent"))

    await adapter.create_session(session_cfg)

    assert fake_impl.create_calls
    forwarded = fake_impl.create_calls[0]
    assert forwarded["system_message"] == {
        "mode": "replace",
        "content": "system prompt text",
    }
    assert forwarded["config_dir"] == "/tmp/copilot-agent"
    assert forwarded["mcp_servers"] == {
        "lean-lsp": {
            "tools": ["lean_goal"],
            "command": "uvx",
            "args": ["lean-lsp-mcp"],
        }
    }


@pytest.mark.asyncio
async def test_copilot_client_propagates_malformed_mcp_server_payload_type_error() -> None:
    """Malformed MCP payloads should reproduce the underlying SDK's type error."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        with pytest.raises(TypeError, match="t.asString is not a function"):
            await client.create_session(
                {
                    "on_permission_request": object(),
                    "tools": [],
                    "model": "gpt-4",
                    "streaming": True,
                    "skill_directories": [],
                    "system_message": {"mode": "append", "content": "system prompt text"},
                    "reasoning_effort": "high",
                    "mcp_servers": {
                        "lean-lsp": {
                            "tools": ["lean_goal"],
                            "command": "uvx",
                            "args": "lean-lsp-mcp",
                        }
                    },
                    "custom_agents": [],
                    "config_dir": "/tmp/copilot-agent",
                }
            )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["mcp_servers"]["lean-lsp"]["args"] == "lean-lsp-mcp"


@pytest.mark.asyncio
async def test_copilot_client_create_session_allows_missing_optional_mcp_servers() -> None:
    """Regression: create_session should not crash when mcp_servers is omitted."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        await client.create_session(
            {
                "on_permission_request": object(),
                "tools": [],
                "model": "gpt-4",
                "streaming": True,
                "skill_directories": [],
                "system_message": {"mode": "append", "content": "system prompt text"},
                "reasoning_effort": "high",
                "custom_agents": [],
                "config_dir": "/tmp/copilot-agent",
            }
        )

    assert sdk.create_session_calls