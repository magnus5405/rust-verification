"""Parameter-focused regression tests for the Copilot adapter boundary."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

from copilot.session import SystemMessageConfig
from copilot.tools import Tool
import pytest

from src.models.adapters import _CopilotClientAdapterImpl, CopilotRequestHandler
from src.models.model_interface import (
    SDKSession,
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.models.sdk.copilot import CopilotClientImpl
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner

def mock_logger(x: str) -> None:
    print(x)

class AllowAllRequestHandler(ToolRequestHandler):
    """Minimal permission handler used to satisfy session construction."""

    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        return result


def _sdk_session(
    session_id: str = "sdk-session",
    workspace_path: str | Path | None = "/tmp/copilot-workspace",
) -> Any:
    return SimpleNamespace(session_id=session_id, workspace_path=workspace_path)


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
        return cast(SDKSession, _sdk_session())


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
        return _sdk_session()


class KeywordOnlySessionSdk:
    """Fake of current Copilot SDK create_session keyword-only signature."""

    def __init__(self) -> None:
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.list_models = AsyncMock(return_value=[])
        self.get_auth_status = AsyncMock(return_value=MagicMock(isAuthenticated=True, login="ok"))
        self.create_session_calls: list[dict[str, Any]] = []

    async def create_session(
        self,
        *,
        session_id: str,
        client_name: str,
        tools: list[Tool],
        system_message: SystemMessageConfig,
        on_permission_request: Any,
        model: str | None = None,
        reasoning_effort: str | None = None,
        working_directory: str | None = None,
        excluded_tools: list[str] | None = None,
        available_tools: list[Tool] | None = None,
        on_user_input_request: Any = None,
        infinite_sessions: dict[str, Any] | None = None,
        hooks: dict[str, Any] | None = None,
        provider = None,
        streaming: bool = True,
        mcp_servers: dict[str, Any] | None = None,
        custom_agents: list[Any] | None = None,
        agent: Any = None,
        config_dir: str | None = None,
        skill_directories: list[str] | None = None,
        disabled_skills: list[str] | None = None,
        on_event: Any = None,
        commands: dict[str, Any] | None = None,
        on_elicitation_request: Any = None,
        create_session_fs_handler: Any = None,
    ) -> Any:
        self.create_session_calls.append(
            {
                "session_id": session_id,
                "client_name": client_name,
                "tools": tools,
                "system_message": system_message,
                "on_permission_request": on_permission_request,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "working_directory": working_directory,
                "excluded_tools": excluded_tools,
                "available_tools": available_tools,
                "on_user_input_request": on_user_input_request,
                "infinite_sessions": infinite_sessions,
                "hooks": hooks,
                "provider": provider,
                "streaming": streaming,
                "mcp_servers": mcp_servers,
                "custom_agents": custom_agents,
                "agent": agent,
                "config_dir": config_dir,
                "skill_directories": skill_directories,
                "disabled_skills": disabled_skills,
                "on_event": on_event,
                "commands": commands,
                "on_elicitation_request": on_elicitation_request,
                "create_session_fs_handler": create_session_fs_handler,
            }
        )
        return _sdk_session()


class UninspectableKeywordSessionSdk:
    """Fake current-style SDK whose create_session signature cannot be inspected."""

    def __init__(self) -> None:
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.list_models = AsyncMock(return_value=[])
        self.get_auth_status = AsyncMock(return_value=MagicMock(isAuthenticated=True, login="ok"))
        self.create_session_calls: list[dict[str, Any]] = []

    async def create_session(self, *args: Any, **kwargs: Any) -> Any:
        if args:
            raise AssertionError("create_session must not receive a positional config")
        self.create_session_calls.append(kwargs)
        return _sdk_session()


class MissingSessionIdSdk(ValidatingSdk):
    """Fake SDK response missing the session identifier."""

    async def create_session(self, **kwargs: Any) -> Any:
        self.create_session_calls.append(kwargs)
        return SimpleNamespace(workspace_path="/tmp/copilot-workspace")


class MissingWorkspacePathSdk(ValidatingSdk):
    """Fake SDK response missing the workspace path for a session that requires it."""

    async def create_session(self, **kwargs: Any) -> Any:
        self.create_session_calls.append(kwargs)
        return _sdk_session(workspace_path=None)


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
async def test_copilot_client_preserves_structured_mcp_server_payload() -> None:
    """Structured MCP payloads should reach the SDK without string coercion."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    mock_permission_handler = AllowAllRequestHandler()
    adapted_mock_permission_handler = CopilotRequestHandler(mock_permission_handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        await client.create_session(
            {
                "on_permission_request": adapted_mock_permission_handler,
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
                        "args": ["lean-lsp-mcp"],
                    }
                },
                "custom_agents": [],
                "config_dir": "/tmp/copilot-agent",
            }
        )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["mcp_servers"]["lean-lsp"]["args"] == ["lean-lsp-mcp"]


@pytest.mark.asyncio
async def test_copilot_client_supports_keyword_only_create_session_sdk(tmp_path) -> None:
    """Current Copilot SDK create_session requires keyword args, not a config positional."""
    sdk = KeywordOnlySessionSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_mock_permission_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        await client.create_session(
            {
                "on_permission_request": adapted_mock_permission_handler,
                "tools": [],
                "model": "gpt-5.3-codex",
                "streaming": True,
                "skill_directories": [],
                "reasoning_effort": "xhigh",
                "working_directory": "/tmp/bench",
                "excluded_tools": ["task"],
            }
        )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["model"] == "gpt-5.3-codex"
    assert sdk.create_session_calls[0]["reasoning_effort"] == "xhigh"
    assert sdk.create_session_calls[0]["working_directory"] == "/tmp/bench"
    assert sdk.create_session_calls[0]["excluded_tools"] == ["task"]


@pytest.mark.asyncio
async def test_copilot_client_starts_session_with_model_and_reasoning_when_signature_uninspectable() -> None:
    """Regression: current SDK session creation must not receive a positional config."""
    sdk = UninspectableKeywordSessionSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)
    signature_patch = patch(
        "src.models.sdk.copilot.inspect.signature",
        side_effect=ValueError("signature unavailable"),
    )

    mock_handler = AllowAllRequestHandler()
    adapted_mock_handler = CopilotRequestHandler(mock_handler, mock_logger)

    with env_patch, sdk_patch, signature_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        await client.create_session(
            {
                "on_permission_request": adapted_mock_handler,
                "model": "gpt-5.3-codex",
                "reasoning_effort": "xhigh",
            }
        )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["model"] == "gpt-5.3-codex"
    assert sdk.create_session_calls[0]["reasoning_effort"] == "xhigh"


@pytest.mark.asyncio
async def test_copilot_client_rejects_sdk_session_without_session_id(tmp_path: Path) -> None:
    sdk = MissingSessionIdSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, runtime, runner = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        with pytest.raises(RuntimeError, match="session_id"):
            await client.create_session({"on_permission_request": adapted_handler})


@pytest.mark.asyncio
async def test_copilot_client_rejects_missing_required_workspace_path(tmp_path: Path) -> None:
    sdk = MissingWorkspacePathSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    pipeline, handler, runtime, runner = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        with pytest.raises(RuntimeError, match="workspace_path"):
            await client.create_session(
                {
                    "on_permission_request": adapted_handler,
                    "infinite_sessions": {"enabled": True},
                }
            )


@pytest.mark.asyncio
async def test_copilot_client_create_session_allows_missing_optional_mcp_servers(tmp_path) -> None:
    """Regression: create_session should not crash when mcp_servers is omitted."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl(model_name="gpt-4")
        await client.create_session(
            {
                "on_permission_request": adapted_handler,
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
