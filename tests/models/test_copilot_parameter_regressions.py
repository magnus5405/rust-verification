"""Parameter-focused regression tests for the Copilot adapter boundary."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

from copilot import ModelCapabilitiesOverride, ModelLimitsOverride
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
from src.models.sdk.copilot import CopilotClientImpl, _copilot_client_config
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
        provider: Any = None,
        streaming: bool = True,
        include_sub_agent_streaming_events: bool | None = None,
        mcp_servers: dict[str, Any] | None = None,
        custom_agents: list[Any] | None = None,
        default_agent: dict[str, Any] | None = None,
        agent: Any = None,
        config_dir: str | None = None,
        skill_directories: list[str] | None = None,
        disabled_skills: list[str] | None = None,
        on_event: Any = None,
        commands: dict[str, Any] | None = None,
        on_elicitation_request: Any = None,
        create_session_fs_handler: Any = None,
        github_token: str | None = None,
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
                "include_sub_agent_streaming_events": include_sub_agent_streaming_events,
                "mcp_servers": mcp_servers,
                "custom_agents": custom_agents,
                "default_agent": default_agent,
                "agent": agent,
                "config_dir": config_dir,
                "skill_directories": skill_directories,
                "disabled_skills": disabled_skills,
                "on_event": on_event,
                "commands": commands,
                "on_elicitation_request": on_elicitation_request,
                "create_session_fs_handler": create_session_fs_handler,
                "github_token": github_token,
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

    await adapter.create_session(session_cfg)

    assert fake_impl.create_calls
    forwarded = fake_impl.create_calls[0]
    assert forwarded["system_message"] == {
        "mode": "replace",
        "content": "system prompt text",
    }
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
        client = CopilotClientImpl()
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
async def test_copilot_client_preserves_model_capabilities_override() -> None:
    """Model capability overrides should reach the Copilot SDK create_session call."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    mock_permission_handler = AllowAllRequestHandler()
    adapted_mock_permission_handler = CopilotRequestHandler(mock_permission_handler, mock_logger)
    capabilities = ModelCapabilitiesOverride(
        limits=ModelLimitsOverride(max_context_window_tokens=1_048_576)
    )

    with env_patch, sdk_patch:
        client = CopilotClientImpl()
        await client.create_session(
            cast(
                Any,
                {
                    "on_permission_request": adapted_mock_permission_handler,
                    "tools": [],
                    "model": "deepseek-v4-pro:cloud",
                    "model_capabilities": capabilities,
                },
            )
        )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["model_capabilities"] is capabilities


@pytest.mark.asyncio
async def test_copilot_client_does_not_require_github_token_for_ollama_session() -> None:
    """Ollama/OpenAI-compatible provider sessions should not need GitHub auth."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {}, clear=True)
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)
    token_patch = patch(
        "src.models.sdk.copilot._get_github_token",
        side_effect=AssertionError("GITHUB_TOKEN should not be read for Ollama"),
    )

    mock_permission_handler = AllowAllRequestHandler()
    adapted_mock_permission_handler = CopilotRequestHandler(mock_permission_handler, mock_logger)

    with env_patch, sdk_patch as sdk_ctor, token_patch:
        client = CopilotClientImpl()
        await client.create_session(
            cast(
                Any,
                {
                    "on_permission_request": adapted_mock_permission_handler,
                    "tools": [],
                    "model": "gpt-oss:20b",
                    "provider": {
                        "type": "openai",
                        "wire_api": "completions",
                        "base_url": "http://localhost:11434/v1",
                    },
                    "_provider_kind": "ollama",
                },
            )
        )

    assert sdk.create_session_calls
    assert sdk.get_auth_status.await_count == 0
    sdk_config = sdk_ctor.call_args.args[0]
    assert getattr(sdk_config, "github_token", None) is None
    assert getattr(sdk_config, "use_logged_in_user", None) is False


@pytest.mark.asyncio
async def test_copilot_client_does_not_require_github_token_for_custom_openai_base_url() -> None:
    """Legacy OpenAI-compatible payloads can be identified by their custom base URL."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {}, clear=True)
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)
    token_patch = patch(
        "src.models.sdk.copilot._get_github_token",
        side_effect=AssertionError("GITHUB_TOKEN should not be read for compatible providers"),
    )

    mock_permission_handler = AllowAllRequestHandler()
    adapted_mock_permission_handler = CopilotRequestHandler(mock_permission_handler, mock_logger)

    with env_patch, sdk_patch, token_patch:
        client = CopilotClientImpl()
        await client.create_session(
            {
                "on_permission_request": adapted_mock_permission_handler,
                "tools": [],
                "model": "compatible-model",
                "provider": {
                    "type": "openai",
                    "wire_api": "completions",
                    "base_url": "http://example.test/v1",
                },
            }
        )

    assert sdk.create_session_calls
    assert sdk.get_auth_status.await_count == 0


@pytest.mark.asyncio
async def test_copilot_client_requires_github_token_for_openai_provider() -> None:
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {}, clear=True)
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)
    token_patch = patch(
        "src.models.sdk.copilot._get_github_token",
        side_effect=EnvironmentError("GITHUB_TOKEN not set"),
    )

    mock_permission_handler = AllowAllRequestHandler()
    adapted_mock_permission_handler = CopilotRequestHandler(mock_permission_handler, mock_logger)

    with env_patch, sdk_patch, token_patch:
        client = CopilotClientImpl()
        with pytest.raises(EnvironmentError, match="GITHUB_TOKEN"):
            await client.create_session(
                cast(
                    Any,
                    {
                        "on_permission_request": adapted_mock_permission_handler,
                        "tools": [],
                        "model": "gpt-4.1",
                        "provider": {
                            "type": "openai",
                            "wire_api": "responses",
                            "base_url": "https://api.openai.com/v1",
                        },
                        "_provider_kind": "openai",
                    },
                )
            )

    assert sdk.create_session_calls == []


@pytest.mark.asyncio
async def test_copilot_client_supports_keyword_only_create_session_sdk(tmp_path: Path) -> None:
    """Current Copilot SDK create_session requires keyword args, not a config positional."""
    sdk = KeywordOnlySessionSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_mock_permission_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl()
        await client.create_session(
            {
                "on_permission_request": adapted_mock_permission_handler,
                "tools": [],
                "model": "gpt-5.3-codex",
                "streaming": True,
                "skill_directories": [],
                "reasoning_effort": "xhigh",
                "working_directory": "/tmp/bench",
                "default_agent": {"excluded_tools": ["subagent_write_rust_tests"]},
                "include_sub_agent_streaming_events": True,
            }
        )

    assert sdk.create_session_calls
    assert sdk.create_session_calls[0]["model"] == "gpt-5.3-codex"
    assert sdk.create_session_calls[0]["reasoning_effort"] == "xhigh"
    assert sdk.create_session_calls[0]["working_directory"] == "/tmp/bench"
    assert sdk.create_session_calls[0]["default_agent"] == {
        "excluded_tools": ["subagent_write_rust_tests"]
    }
    assert sdk.create_session_calls[0]["include_sub_agent_streaming_events"] is True


def test_copilot_subprocess_config_uses_short_session_idle_timeout() -> None:
    config = _copilot_client_config("ghp_fake_for_tests")

    assert config.session_idle_timeout_seconds == 60


@pytest.mark.asyncio
async def test_copilot_client_rejects_sdk_session_without_session_id(tmp_path: Path) -> None:
    sdk = MissingSessionIdSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, runtime, runner = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl()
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
        client = CopilotClientImpl()
        with pytest.raises(RuntimeError, match="workspace_path"):
            await client.create_session(
                {
                    "on_permission_request": adapted_handler,
                    "infinite_sessions": {"enabled": True},
                }
            )


@pytest.mark.asyncio
async def test_copilot_client_create_session_allows_missing_optional_mcp_servers(
    tmp_path: Path,
) -> None:
    """Regression: create_session should not crash when mcp_servers is omitted."""
    sdk = ValidatingSdk()
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=sdk)

    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    adapted_handler = CopilotRequestHandler(handler, mock_logger)

    with env_patch, sdk_patch:
        client = CopilotClientImpl()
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
