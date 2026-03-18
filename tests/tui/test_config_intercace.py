"""
Tests for the configuration functionality of the benchmark TUI.
"""

import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.tui.config_interface import CopilotConfiguration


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
