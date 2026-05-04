"""
Tests for the configuration functionality of the benchmark TUI.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.model_interface import ModelSelectionOption, SdkSelectionOption
from src.tui.config.screen import SDKConfiguration
from src.tui.models import (
    ProviderSettings,
    ResolvedAppConfig,
    ResolvedProviderConfig,
    ResolvedSdkConfig,
    SdkSettings,
    TuiSettings,
)


class TestSDKConfigurationTui:
    """Light-touch tests for the Textual TUI's boot and widget state."""

    @pytest.mark.asyncio
    async def test_status_bar_shows_missing_token_message_on_boot(self) -> None:
        """When GITHUB_TOKEN is absent the status bar must tell the user."""
        from textual.widgets import Static

        mock_provider = AsyncMock()
        mock_provider.start.side_effect = EnvironmentError(
            "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
        )
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                status = app.query_one("#status-bar", Static)
                assert "GITHUB_TOKEN" in str(status.render())

    @pytest.mark.asyncio
    async def test_chat_input_is_disabled_until_a_model_is_ready(self) -> None:
        """Without a successfully loaded model the chat input should stay locked."""
        from textual.widgets import Input

        mock_provider = AsyncMock()
        mock_provider.start.side_effect = EnvironmentError(
            "GITHUB_TOKEN not set. Add it in the Configuration screen or .env in the project root."
        )
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                chat_input = app.query_one("#chat-input", Input)
                assert chat_input.disabled

    @pytest.mark.asyncio
    async def test_status_bar_shows_authenticated_user_after_successful_boot(self) -> None:
        """A mocked-out boot should display 'Authenticated as …' in the status bar."""
        from textual.widgets import Static

        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = [
            ModelSelectionOption(id="gpt-test", name="GPT Test"),
        ]
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"}),
            patch(
                "src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry
            ),
        ):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                status = app.query_one("#status-bar", Static)
                assert "Authenticated" in str(status.render())

    @pytest.mark.asyncio
    async def test_chat_input_is_enabled_after_successful_boot(self) -> None:
        """After a successful boot the chat input should accept text."""
        from textual.widgets import Input

        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = [
            ModelSelectionOption(id="gpt-test", name="GPT Test"),
        ]
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_fake_for_tests"}),
            patch(
                "src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry
            ),
        ):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.5)
                chat_input = app.query_one("#chat-input", Input)
                assert not chat_input.disabled

    @pytest.mark.asyncio
    async def test_saved_copilot_token_populates_credentials_field(self) -> None:
        """The credential form should show the resolved Copilot token when available."""
        from textual.widgets import Input

        persisted = TuiSettings(
            sdks={"copilot": SdkSettings(api_key="ghp_saved")},
            providers={"default": ProviderSettings(type="copilot", api_key="ghp_saved")},
        )
        resolved = ResolvedAppConfig(
            selected_sdk="copilot",
            selected_provider="default",
            verification_method="aeneas",
            sdks={"copilot": ResolvedSdkConfig(sdk_id="copilot", api_key="ghp_saved")},
            providers={
                "default": ResolvedProviderConfig(
                    provider_id="default",
                    type="copilot",
                    api_key="ghp_saved",
                )
            },
        )
        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = []
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with (
            patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry),
            patch("src.tui.config.screen.load_screen_settings", return_value=(persisted, resolved)),
        ):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                token_input = app.query_one("#sdk-api-key", Input)
                assert token_input.value == "ghp_saved"

    @pytest.mark.asyncio
    async def test_save_clears_reasoning_for_models_without_reasoning_support(self) -> None:
        """Saving an unsupported model should explicitly clear stale reasoning effort."""
        mock_provider = AsyncMock()
        mock_provider.start.return_value = None
        mock_provider.get_authenticated_user.return_value = "octocat"
        mock_provider.list_models.return_value = [
            ModelSelectionOption(id="gpt-4.1", name="GPT 4.1"),
        ]
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        persisted = TuiSettings(
            sdks={"copilot": SdkSettings(reasoning_effort="high")},
            providers={
                "default": ProviderSettings(type="copilot", reasoning_effort="high")
            },
        )
        resolved = ResolvedAppConfig(
            selected_sdk="copilot",
            selected_provider="default",
            verification_method="aeneas",
            sdks={"copilot": ResolvedSdkConfig(sdk_id="copilot", reasoning_effort="high")},
            providers={
                "default": ResolvedProviderConfig(
                    provider_id="default",
                    type="copilot",
                    reasoning_effort="high",
                )
            },
        )

        with (
            patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry),
            patch("src.tui.config.screen.load_screen_settings", return_value=(persisted, resolved)),
            patch(
                "src.tui.config.screen.load_flat_runtime_config",
                return_value={"verification_method": "aeneas"},
            ),
            patch(
                "src.tui.config.screen.save_provider_preferences",
                return_value=persisted,
            ) as save_mock,
        ):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.3)
                app.on_button_pressed(MagicMock(button=MagicMock(id="save-btn")))
                await pilot.pause(0.2)

        assert save_mock.call_args is not None
        assert save_mock.call_args.kwargs["reasoning_effort"] is None
        assert save_mock.call_args.kwargs["clear_reasoning_effort"] is True
