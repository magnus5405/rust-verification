"""Tests for the Copilot SDK client and configuration TUI."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.config.config import SettingsManager
from src.models.sdk.copilot import CopilotClientImpl


# Helpers
def make_sdk_mock(response_text: str = "fn answer() -> i32 { 42 }") -> AsyncMock:
    """Build a minimal Copilot SDK mock.

    The mock behaves just enough for CopilotClient to drive it:
    – reports the user as authenticated
    – fires ASSISTANT_MESSAGE_DELTA + ASSISTANT_USAGE + SESSION_IDLE
      so the client collects tokens and assembles the response
    """
    from copilot.generated.session_events import SessionEventType

    sdk = AsyncMock()
    sdk.get_auth_status.return_value = MagicMock(isAuthenticated=True, login="test-user")

    async def create_session(cfg: object) -> AsyncMock:
        session = AsyncMock()
        session.session_id = "test-session"
        session.workspace_path = "/tmp/copilot-workspace"
        _handler = None

        def register(handler: Any) -> None:
            nonlocal _handler
            _handler = handler

        session.on = register

        async def send_and_wait(_msg: Any) -> None:
            if not _handler:
                return
            _handler(
                MagicMock(
                    type=SessionEventType.ASSISTANT_MESSAGE_DELTA,
                    data=MagicMock(delta_content=response_text),
                )
            )
            _handler(
                MagicMock(
                    type=SessionEventType.ASSISTANT_USAGE,
                    data=MagicMock(input_tokens=10, output_tokens=5),
                )
            )
            _handler(MagicMock(type=SessionEventType.SESSION_IDLE))

        session.send_and_wait = send_and_wait
        return session

    sdk.create_session = create_session
    return sdk


def patch_client(response_text: str = "fn answer() -> i32 { 42 }") -> tuple[Any, Any]:
    """Return (env_patch, sdk_patch) that let CopilotClient run without a real token."""
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.models.sdk.copilot.SdkClient", return_value=make_sdk_mock(response_text))
    return env_patch, sdk_patch


# Initialisation and configuration
class TestCopilotClientInitialisation:
    """How the client resolves its model name and reasoning effort at startup."""

    def test_explicit_model_name_overrides_config_yaml(self) -> None:
        """Passing model_name should win over whatever is in config.yaml."""
        client = CopilotClientImpl(model_name="claude-3-opus")
        assert client.model_name == "claude-3-opus"

    def test_reasoning_effort_can_be_supplied_via_config_dict(self) -> None:
        """A reasoning_effort key in the config dict must be stored on the client."""
        client = CopilotClientImpl(model_name="gpt-4", config={"reasoning_effort": "high"})
        assert client._reasoning_effort == "high"

    def test_model_falls_back_to_config_yaml_when_omitted(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Without an explicit model_name, the client reads the saved config.yaml."""
        monkeypatch.setattr("src.models.sdk.copilot.load_config", lambda: {"model": "saved-model"})

        client = CopilotClientImpl()
        assert client.model_name == "saved-model"

    def test_reasoning_effort_falls_back_to_config_yaml(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """saved reasoning_effort in config.yaml is picked up when nothing is passed."""
        monkeypatch.setattr(
            "src.models.sdk.copilot.load_config",
            lambda: {"model": "gpt-4", "reasoning_effort": "low"},
        )

        client = CopilotClientImpl()
        assert client._reasoning_effort == "low"

    @pytest.mark.asyncio
    async def test_start_passes_typed_subprocess_config_to_sdk(self) -> None:
        """The current Copilot SDK expects config attributes, not a raw dict."""
        env_p, sdk_p = patch_client()
        with env_p, sdk_p as sdk_ctor:
            client = CopilotClientImpl(model_name="gpt-4")
            await client.start()

        sdk_config = sdk_ctor.call_args.args[0]
        assert getattr(sdk_config, "github_token", None) == "ghp_fake_for_tests"
        assert getattr(sdk_config, "use_logged_in_user", None) is False


# Metadata tracking and logging
class TestCopilotClientTracking:
    """Token counts and interaction metadata are recorded faithfully."""

    @pytest.mark.asyncio
    async def test_token_usage_starts_at_zero_before_any_call(self) -> None:
        env_p, sdk_p = patch_client()
        with env_p, sdk_p:
            client = CopilotClientImpl(model_name="gpt-4")
            assert client.get_token_usage() == {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }


class TestCopilotModelDiscovery:
    """Model metadata listing for reasoning selection in CLI runs."""

    @pytest.mark.asyncio
    async def test_list_models_filters_disabled_and_preserves_reasoning_metadata(self) -> None:
        env_p, sdk_p = patch_client()
        with env_p, sdk_p as sdk_ctor:
            sdk = sdk_ctor.return_value
            sdk.list_models.return_value = [
                MagicMock(
                    id="gpt-5.3-codex",
                    name="GPT-5.3 Codex",
                    supported_reasoning_efforts=["low", "medium", "high"],
                    default_reasoning_effort="medium",
                    policy=MagicMock(state="enabled"),
                ),
                MagicMock(
                    id="disabled-model",
                    name="Disabled",
                    supported_reasoning_efforts=["high"],
                    default_reasoning_effort="high",
                    policy=MagicMock(state="disabled"),
                ),
            ]

            client = CopilotClientImpl(model_name="gpt-4")
            models = await client.list_models()
            await client.stop()

        assert [m.id for m in models] == ["gpt-5.3-codex"]
        assert models[0].supported_reasoning_efforts == ["low", "medium", "high"]
        assert models[0].default_reasoning_effort == "medium"


# Error handling and edge cases
class TestCopilotClientErrors:
    """The client surfaces configuration and authentication problems clearly."""

    @pytest.mark.asyncio
    async def test_start_raises_environment_error_when_token_is_missing(self) -> None:
        """EnvironmentError should be raised (not swallowed) when the token is absent."""
        with patch(
            "src.models.sdk.copilot._get_github_token",
            side_effect=EnvironmentError("GITHUB_TOKEN not set. Add it to .env"),
        ):
            client = CopilotClientImpl(model_name="gpt-4")
            with pytest.raises(EnvironmentError, match="GITHUB_TOKEN"):
                await client.start()

    @pytest.mark.asyncio
    async def test_start_raises_runtime_error_when_copilot_auth_fails(self) -> None:
        """Even with a token, a negative auth check from the SDK raises RuntimeError."""
        unauthenticated_sdk = make_sdk_mock()
        unauthenticated_sdk.get_auth_status.return_value = MagicMock(isAuthenticated=False)

        env_p = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_bad_token"})
        sdk_p = patch("src.models.sdk.copilot.SdkClient", return_value=unauthenticated_sdk)

        with env_p, sdk_p:
            client = CopilotClientImpl(model_name="gpt-4")
            with pytest.raises(RuntimeError, match="authentication failed"):
                await client.start()

    @pytest.mark.asyncio
    async def test_calling_start_a_second_time_is_a_no_op(self) -> None:
        """start() is idempotent — the SDK should only be initialised once."""
        sdk_mock = make_sdk_mock()
        env_p = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
        sdk_p = patch("src.models.sdk.copilot.SdkClient", return_value=sdk_mock)

        with env_p, sdk_p:
            client = CopilotClientImpl(model_name="gpt-4")
            await client.start()
            await client.start()  # should return early, not call SDK.start() twice
            assert sdk_mock.start.call_count == 1
            await client.stop()

    @pytest.mark.asyncio
    async def test_stop_on_a_client_that_was_never_started_is_safe(self) -> None:
        """Calling stop() before start() should exit cleanly without raising."""
        env_p, _ = patch_client()
        with env_p:
            client = CopilotClientImpl(model_name="gpt-4")
            await client.stop()  # _sdk is None, nothing should blow up


# GitHub user fetching
class TestFetchGitHubUser:
    """SDKConfiguration._fetch_github_user queries the GitHub REST API."""

    def _make_url_response(self, body: dict[str, Any]) -> MagicMock:
        """Return a context-manager mock that yields the given JSON body."""
        resp = MagicMock()
        resp.read.return_value = json.dumps(body).encode()
        resp.__enter__ = lambda s: s
        resp.__exit__ = MagicMock(return_value=False)
        return resp

    def test_returns_login_when_api_responds_successfully(self) -> None:
        fake_resp = self._make_url_response({"login": "octocat"})
        with patch.object(urllib.request, "urlopen", return_value=fake_resp):
            result = SettingsManager.get_github_user("ghp_token")
        assert result == "octocat"

    def test_returns_none_when_api_raises_a_network_error(self) -> None:
        with patch.object(urllib.request, "urlopen", side_effect=OSError("timeout")):
            result = SettingsManager.get_github_user("ghp_bad")
        assert result is None

    def test_returns_none_when_response_body_has_no_login_field(self) -> None:
        fake_resp = self._make_url_response({"id": 1})  # login key absent
        with patch.object(urllib.request, "urlopen", return_value=fake_resp):
            result = SettingsManager.get_github_user("ghp_token")
        assert result is None
