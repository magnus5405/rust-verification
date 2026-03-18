"""Tests for the Copilot SDK client and configuration TUI."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml

from src.agent.sdk.copilot import CopilotClient
from src.benchmark.benchmark import BenchmarkApp
from src.tui.config_interface import CopilotConfiguration
from src.agent.config import (
    load_config,
    save_config,
    _fetch_github_user,
)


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

    async def create_session(cfg):
        session = AsyncMock()
        _handler = None

        def register(handler):
            nonlocal _handler
            _handler = handler

        session.on = register

        async def send_and_wait(_msg):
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


def patch_client(response_text: str = "fn answer() -> i32 { 42 }"):
    """Return (env_patch, sdk_patch) that let CopilotClient run without a real token."""
    env_patch = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
    sdk_patch = patch("src.agent.sdk.copilot.SdkClient", return_value=make_sdk_mock(response_text))
    return env_patch, sdk_patch


# Initialisation and configuration
class TestCopilotClientInitialisation:
    """How the client resolves its model name and reasoning effort at startup."""

    def test_explicit_model_name_overrides_config_yaml(self):
        """Passing model_name should win over whatever is in config.yaml."""
        client = CopilotClient(model_name="claude-3-opus")
        assert client.model_name == "claude-3-opus"

    def test_reasoning_effort_can_be_supplied_via_config_dict(self):
        """A reasoning_effort key in the config dict must be stored on the client."""
        client = CopilotClient(model_name="gpt-4", config={"reasoning_effort": "high"})
        assert client._reasoning_effort == "high"

    def test_model_falls_back_to_config_yaml_when_omitted(self, tmp_path, monkeypatch):
        """Without an explicit model_name, the client reads the saved config.yaml."""
        monkeypatch.setattr("src.agent.sdk.copilot.load_config", lambda: {"model": "saved-model"})

        client = CopilotClient()
        assert client.model_name == "saved-model"

    def test_reasoning_effort_falls_back_to_config_yaml(self, tmp_path, monkeypatch):
        """saved reasoning_effort in config.yaml is picked up when nothing is passed."""
        monkeypatch.setattr(
            "src.agent.sdk.copilot.load_config",
            lambda: {"model": "gpt-4", "reasoning_effort": "low"},
        )

        client = CopilotClient()
        assert client._reasoning_effort == "low"


# Client generation
class TestCopilotClientGeneration:
    """Each of the four generation methods calls the right agent and returns text."""

    @pytest.mark.asyncio
    async def test_generate_code_returns_the_completion_text(self):
        """generate_code should pass the prompt to the code agent and return its output."""
        env_p, sdk_p = patch_client("fn hello() {}")
        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            result = await client.generate_code("Write a hello function")
            assert result == "fn hello() {}"
            await client.stop()

    @pytest.mark.asyncio
    async def test_generate_spec_embeds_code_and_properties_in_prompt(self):
        """generate_spec must wrap the code in a ```rust block alongside the requirements."""
        captured: list[str] = []
        env_p, sdk_p = patch_client()

        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            original = client._run_agent

            async def spy(name, system, user):
                captured.append(user)
                return await original(name, system, user)

            client._run_agent = spy
            code = "fn add(a: i32, b: i32) -> i32 { a + b }"
            await client.generate_spec(code, "must handle overflow")
            await client.stop()

        assert "```rust" in captured[0], "code should be in a rust fenced block"
        assert code in captured[0]
        assert "must handle overflow" in captured[0]

    @pytest.mark.asyncio
    async def test_generate_tests_embeds_code_and_requirements(self):
        """generate_tests bundles the implementation with the test requirements."""
        captured: list[str] = []
        env_p, sdk_p = patch_client()

        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            original = client._run_agent

            async def spy(name, system, user):
                captured.append(user)
                return await original(name, system, user)

            client._run_agent = spy
            code = "fn sub(a: i32, b: i32) -> i32 { a - b }"
            await client.generate_tests(code, "cover edge cases")
            await client.stop()

        assert "```rust" in captured[0]
        assert code in captured[0]
        assert "cover edge cases" in captured[0]

    @pytest.mark.asyncio
    async def test_generate_proof_includes_both_code_and_specification(self):
        """generate_proof must forward the implementation AND its spec to the agent."""
        captured: list[str] = []
        env_p, sdk_p = patch_client()

        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            original = client._run_agent

            async def spy(name, system, user):
                captured.append(user)
                return await original(name, system, user)

            client._run_agent = spy
            code = "fn mul(a: i32, b: i32) -> i32 { a * b }"
            spec = "ensures result == a * b"
            await client.generate_proof(code, spec, "prove correctness")
            await client.stop()

        assert code in captured[0]
        assert spec in captured[0]
        assert "prove correctness" in captured[0]


# Metadata tracking and logging
class TestCopilotClientTracking:
    """Token counts and interaction metadata are recorded faithfully."""

    @pytest.mark.asyncio
    async def test_token_usage_starts_at_zero_before_any_call(self):
        env_p, sdk_p = patch_client()
        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            assert client.get_token_usage() == {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

    @pytest.mark.asyncio
    async def test_tokens_accumulate_across_multiple_generation_calls(self):
        """Each call should add to the running tally (mock sends 10 in + 5 out per call)."""
        env_p, sdk_p = patch_client()
        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            await client.generate_code("task one")
            await client.generate_code("task two")
            usage = client.get_token_usage()
            assert usage["prompt_tokens"] == 20
            assert usage["completion_tokens"] == 10
            assert usage["total_tokens"] == 30
            await client.stop()

    @pytest.mark.asyncio
    async def test_each_call_appends_an_interaction_with_the_right_agent_tag(self):
        """Interactions list grows by one entry per generate_* call."""
        env_p, sdk_p = patch_client()
        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            await client.generate_code("write something")
            await client.generate_tests("fn x() {}", "test it")
            interactions = client.get_interactions()

            assert len(interactions) == 2
            assert interactions[0]["agent"] == "code"
            assert interactions[1]["agent"] == "tests"
            assert all(i["elapsed_seconds"] >= 0 for i in interactions)
            await client.stop()

    @pytest.mark.asyncio
    async def test_session_summary_aggregates_all_interaction_totals(self):
        """The summary should reflect the sum of every interaction in the session."""
        env_p, sdk_p = patch_client()
        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            await client.generate_code("any task")
            summary = client.get_session_summary()

            assert summary["model"] == "gpt-4"
            assert summary["interaction_count"] == 1
            assert summary["total_input_tokens"] == 10
            assert summary["total_output_tokens"] == 5
            assert summary["total_tokens"] == 15
            assert len(summary["interactions"]) == 1
            await client.stop()


# Error handling and edge cases
class TestCopilotClientErrors:
    """The client surfaces configuration and authentication problems clearly."""

    @pytest.mark.asyncio
    async def test_start_raises_environment_error_when_token_is_missing(self):
        """EnvironmentError should be raised (not swallowed) when the token is absent."""
        with patch(
            "src.agent.sdk.copilot._get_github_token",
            side_effect=EnvironmentError("GITHUB_TOKEN not set. Add it to .env"),
        ):
            client = CopilotClient(model_name="gpt-4")
            with pytest.raises(EnvironmentError, match="GITHUB_TOKEN"):
                await client.start()

    @pytest.mark.asyncio
    async def test_start_raises_runtime_error_when_copilot_auth_fails(self):
        """Even with a token, a negative auth check from the SDK raises RuntimeError."""
        unauthenticated_sdk = make_sdk_mock()
        unauthenticated_sdk.get_auth_status.return_value = MagicMock(isAuthenticated=False)

        env_p = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_bad_token"})
        sdk_p = patch("src.agent.sdk.copilot.SdkClient", return_value=unauthenticated_sdk)

        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            with pytest.raises(RuntimeError, match="authentication failed"):
                await client.start()

    @pytest.mark.asyncio
    async def test_calling_start_a_second_time_is_a_no_op(self):
        """start() is idempotent — the SDK should only be initialised once."""
        sdk_mock = make_sdk_mock()
        env_p = patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"})
        sdk_p = patch("src.agent.sdk.copilot.SdkClient", return_value=sdk_mock)

        with env_p, sdk_p:
            client = CopilotClient(model_name="gpt-4")
            await client.start()
            await client.start()  # should return early, not call SDK.start() twice
            assert sdk_mock.start.call_count == 1
            await client.stop()

    @pytest.mark.asyncio
    async def test_stop_on_a_client_that_was_never_started_is_safe(self):
        """Calling stop() before start() should exit cleanly without raising."""
        env_p, _ = patch_client()
        with env_p:
            client = CopilotClient(model_name="gpt-4")
            await client.stop()  # _sdk is None, nothing should blow up


# Config file helpers
class TestConfigFileHelpers:
    """_load_config and _save_config persist model and reasoning effort to YAML."""

    def test_load_config_returns_empty_dict_when_file_does_not_exist(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", tmp_path / "missing.yaml")
        assert load_config() == {}

    def test_load_config_reads_saved_model_and_reasoning_effort(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("model: gpt-4\nreasoning_effort: low\n")
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        cfg = load_config()
        assert cfg["model"] == "gpt-4"
        assert cfg["reasoning_effort"] == "low"

    def test_save_config_writes_model_name_to_yaml(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("claude-3-5-sonnet")
        saved = yaml.safe_load(cfg_file.read_text())
        assert saved["model"] == "claude-3-5-sonnet"

    def test_save_config_includes_reasoning_effort_when_provided(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("gpt-4o", reasoning_effort="medium")
        saved = yaml.safe_load(cfg_file.read_text())
        assert saved["reasoning_effort"] == "medium"

    def test_save_config_omits_reasoning_effort_when_none_is_passed(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("gpt-4o", reasoning_effort=None)
        saved = yaml.safe_load(cfg_file.read_text())
        assert "reasoning_effort" not in saved

    def test_save_then_load_round_trips_correctly(self, tmp_path, monkeypatch):
        """Persisting config and reading it back must yield the original values."""
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("o3-mini", reasoning_effort="high")
        cfg = load_config()
        assert cfg["model"] == "o3-mini"
        assert cfg["reasoning_effort"] == "high"


# GitHub user fetching
class TestFetchGitHubUser:
    """CopilotConfiguration._fetch_github_user queries the GitHub REST API."""

    def _make_url_response(self, body: dict) -> MagicMock:
        """Return a context-manager mock that yields the given JSON body."""
        resp = MagicMock()
        resp.read.return_value = json.dumps(body).encode()
        resp.__enter__ = lambda s: s
        resp.__exit__ = MagicMock(return_value=False)
        return resp

    def test_returns_login_when_api_responds_successfully(self):
        fake_resp = self._make_url_response({"login": "octocat"})
        with patch.object(urllib.request, "urlopen", return_value=fake_resp):
            result = _fetch_github_user("ghp_token")
        assert result == "octocat"

    def test_returns_none_when_api_raises_a_network_error(self):
        with patch.object(urllib.request, "urlopen", side_effect=OSError("timeout")):
            result = _fetch_github_user("ghp_bad")
        assert result is None

    def test_returns_none_when_response_body_has_no_login_field(self):
        fake_resp = self._make_url_response({"id": 1})  # login key absent
        with patch.object(urllib.request, "urlopen", return_value=fake_resp):
            result = _fetch_github_user("ghp_token")
        assert result is None


# Configuration TUI
class TestCopilotConfigurationTui:
    """Light-touch tests for the Textual TUI's boot and widget state."""

    @pytest.mark.asyncio
    async def test_status_bar_shows_missing_token_message_on_boot(self):
        """When GITHUB_TOKEN is absent the status bar must tell the user."""
        from textual.widgets import Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = CopilotConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                status = app.query_one("#status-bar", Static)
                assert "GITHUB_TOKEN" in str(status.render())

    @pytest.mark.asyncio
    async def test_chat_input_is_disabled_until_a_model_is_ready(self):
        """Without a successfully loaded model the chat input should stay locked."""
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = CopilotConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                chat_input = app.query_one("#chat-input", Input)
                assert chat_input.disabled

    @pytest.mark.asyncio
    async def test_status_bar_shows_authenticated_user_after_successful_boot(self):
        """A mocked-out boot should display 'Authenticated as …' in the status bar."""
        from textual.widgets import Static

        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = []
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [MagicMock(id="copilot", name="GitHub Copilot")]
        mock_registry.create_provider.return_value = mock_provider

        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"}),
            patch(
                "src.tui.config_interface.AgentConfigProviderRegistry", return_value=mock_registry
            ),
        ):
            app = CopilotConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                status = app.query_one("#status-bar", Static)
                assert "Authenticated" in str(status.render())

    @pytest.mark.asyncio
    async def test_chat_input_is_enabled_after_successful_boot(self):
        """After a successful boot the chat input should accept text."""
        from textual.widgets import Input

        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = []
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [MagicMock(id="copilot", name="GitHub Copilot")]
        mock_registry.create_provider.return_value = mock_provider

        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"}),
            patch(
                "src.tui.config_interface.AgentConfigProviderRegistry", return_value=mock_registry
            ),
        ):
            app = CopilotConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                chat_input = app.query_one("#chat-input", Input)
                assert not chat_input.disabled


class TestBenchmarkAppTui:
    """Widget-state tests for the benchmark runner TUI."""

    @pytest.mark.asyncio
    async def test_run_button_stays_enabled_when_idle(self):
        """The run button should remain enabled when idle, even without a name."""
        from textual.widgets import Button, Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                run_button = app.query_one("#run-btn", Button)
                bench_name = app.query_one("#bench-name", Input)

                assert not run_button.disabled

                bench_name.value = "demo-benchmark"
                await pilot.pause(0.2)

                assert not run_button.disabled

    @pytest.mark.asyncio
    async def test_keyboard_run_with_empty_name_shows_warning(self):
        """Ctrl+Enter path should warn instead of trying to start a benchmark."""
        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                with (
                    patch.object(app, "notify") as notify_mock,
                    patch.object(app, "_start_benchmark") as start_mock,
                ):
                    app.action_run_benchmark()

                notify_mock.assert_called_once_with("Enter a benchmark name.", severity="warning")
                start_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_end_button_running_title_and_followup(self):
        """Active benchmarks should swap setup controls for end/follow-up controls."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = object()
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                run_button = app.query_one("#run-btn", Button)
                running_title = app.query_one("#running-title", Static)
                followup_row = app.query_one("#followup-row", Horizontal)
                idle_panel = app.query_one("#idle-panel", Horizontal)

                assert str(run_button.label) == "■ End"
                assert run_button.variant == "error"
                assert "increment-3" in str(running_title.render())
                assert followup_row.display
                assert not idle_panel.display

    @pytest.mark.asyncio
    async def test_active_benchmark_shows_followup_even_without_session(self):
        """The follow-up controls should stay visible for any idle active benchmark."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = None
                app._busy = False
                app._set_benchmark_active(True, benchmark_name="increment-3")
                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert followup_row.display
                assert not followup_input.disabled

    @pytest.mark.asyncio
    async def test_ending_benchmark_restores_setup_controls(self):
        """Ending a benchmark should return the app to setup mode."""
        from textual.containers import Horizontal
        from textual.widgets import Button, Static

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = object()
                app._set_benchmark_active(True, benchmark_name="increment-3")
                container = app.query_one("#output-container")
                await container.mount(Static("old output", id="test-output"))
                app._finalize_benchmark_end()
                await pilot.pause(0.2)

                run_button = app.query_one("#run-btn", Button)
                followup_row = app.query_one("#followup-row", Horizontal)
                idle_panel = app.query_one("#idle-panel", Horizontal)
                children_ids = [child.id for child in container.children]

                assert str(run_button.label) == "▶ Run"
                assert run_button.variant == "success"
                assert not followup_row.display
                assert idle_panel.display
                assert children_ids == ["welcome-msg"]

    @pytest.mark.asyncio
    async def test_run_session_turn_keeps_followup_visible_after_completion(self):
        """A completed agent turn should not crash and should expose follow-up input."""
        from textual.containers import Horizontal
        from textual.widgets import Input

        class DummySession:
            async def send_and_wait(self, payload, timeout=1200):
                return None

        env_without_token = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
        with patch.dict("os.environ", env_without_token, clear=True):
            app = BenchmarkApp()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                app._session = DummySession()
                app._active_workspace = Path("/workspaces/rust-verification/benchmarks/increment-5")
                app._set_benchmark_active(True, benchmark_name="increment-5")

                container = app.query_one("#output-container")
                await app._run_session_turn("continue", container)
                app._busy = False
                app._update_run_button_state()
                await pilot.pause(0.2)

                followup_row = app.query_one("#followup-row", Horizontal)
                followup_input = app.query_one("#followup-input", Input)

                assert followup_row.display
                assert not followup_input.disabled
