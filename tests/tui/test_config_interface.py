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
    async def test_config_screen_has_no_auth_status_bar(self) -> None:
        """The config screen should rely on loading overlays and notifications."""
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
                assert list(app.query("#status-bar")) == []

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
    async def test_boot_loads_models_without_auth_status_lookup(self) -> None:
        """Boot should discover models without rendering an auth-specific status."""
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
                assert list(app.query("#status-bar")) == []
                mock_provider.get_authenticated_user.assert_not_called()
                mock_provider.list_models.assert_called()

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
    async def test_top_model_controls_have_visible_titles(self) -> None:
        """The first-row selectors should have explicit field titles."""
        from textual.widgets import Label

        mock_provider = AsyncMock()
        mock_provider.start.side_effect = EnvironmentError("missing token")
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)

                assert (
                    str(app.query_one("#profile-select-label", Label).render())
                    == "Profile"
                )
                assert str(app.query_one("#model-select-label", Label).render()) == "Model"
                assert (
                    str(app.query_one("#reasoning-select-label", Label).render())
                    == "Reasoning Level"
                )

    @pytest.mark.asyncio
    async def test_load_models_button_loading_state_updates_disabled_state(self) -> None:
        """Loading state should disable the button and show progress text."""
        from textual.widgets import Button

        mock_provider = AsyncMock()
        mock_provider.start.side_effect = EnvironmentError("missing token")
        mock_registry = MagicMock()
        mock_registry.list_sdks.return_value = [SdkSelectionOption(id="default", name="Default")]
        mock_registry.create_provider.return_value = mock_provider

        with patch("src.tui.config.screen.AgentConfigProviderRegistry", return_value=mock_registry):
            app = SDKConfiguration()
            async with app.run_test() as pilot:
                await pilot.pause(0.2)
                button = app.query_one("#load-models-btn", Button)

                app._set_load_models_loading(True)
                assert button.disabled

                app._set_load_models_loading(False)
                assert not button.disabled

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

    def test_profile_name_edit_does_not_clear_or_reload_models(self) -> None:
        """Renaming a profile should not disturb the loaded model choices."""
        app = SDKConfiguration()

        with (
            patch.object(app, "_clear_model_choices") as clear_mock,
            patch.object(app, "_schedule_model_reload_for_connection_change") as reload_mock,
            patch.object(app, "refresh_bindings") as refresh_bindings_mock,
        ):
            app.on_input_changed(
                MagicMock(input=MagicMock(id="provider-id", value="renamed-profile"))
            )

        clear_mock.assert_not_called()
        reload_mock.assert_not_called()
        refresh_bindings_mock.assert_not_called()

    def test_wire_api_change_keeps_loaded_model_choices(self) -> None:
        """Wire API changes affect chat requests, not model discovery."""
        app = SDKConfiguration()
        app.state.session = object()

        with (
            patch.object(app, "_clear_model_choices") as clear_mock,
            patch.object(app, "_load_models_for_current_form") as load_mock,
        ):
            app.on_select_changed(
                MagicMock(select=MagicMock(id="provider-wire-api", has_focus=True))
            )

        clear_mock.assert_not_called()
        load_mock.assert_not_called()
        assert app.state.session is None

    def test_connection_detail_edit_waits_for_input_to_finish(self) -> None:
        """Credential edits should not reload models while the user is typing."""
        app = SDKConfiguration()
        app.state.selected_sdk = "default"
        app.state.resolved_settings = ResolvedAppConfig(
            selected_provider="default",
            providers={
                "default": ResolvedProviderConfig(
                    provider_id="default",
                    type="copilot",
                    api_key="old-token",
                )
            },
        )

        with (
            patch.object(app, "_clear_model_choices") as clear_mock,
            patch.object(app, "_load_models_for_current_form") as load_mock,
            patch.object(app, "refresh_bindings"),
        ):
            app.on_input_changed(
                MagicMock(input=MagicMock(id="sdk-api-key", value="new-token"))
            )

        clear_mock.assert_called_once_with()
        load_mock.assert_not_called()
        assert app._connection_reload_pending is True

    def test_connection_detail_blur_waits_between_connection_fields(self) -> None:
        """Moving between connection fields should not start a model reload."""
        app = SDKConfiguration()
        app._connection_reload_pending = True

        with (
            patch.object(app, "_focused_connection_input_id", return_value="provider-base-url"),
            patch.object(app, "_load_models_for_current_form") as load_mock,
        ):
            app._queue_connection_reload_if_idle()

        load_mock.assert_not_called()
        assert app._connection_reload_pending is True

    def test_connection_detail_finished_input_loads_pending_models(self) -> None:
        """Model reload should happen once connection editing has finished."""
        app = SDKConfiguration()
        app._connection_reload_pending = True

        with (
            patch.object(app, "_focused_connection_input_id", return_value=None),
            patch.object(app, "_connection_details_match_loaded_profile", return_value=False),
            patch.object(app, "_load_models_for_current_form") as load_mock,
        ):
            app._reload_pending_connection_models()

        load_mock.assert_called_once_with()
        assert app._connection_reload_pending is False

    def test_connection_detail_submit_forces_pending_model_load(self) -> None:
        """Submitting a connection field counts as finished input."""
        app = SDKConfiguration()
        app._connection_reload_pending = True

        with (
            patch.object(app, "_focused_connection_input_id", return_value="sdk-api-key"),
            patch.object(app, "_connection_details_match_loaded_profile", return_value=False),
            patch.object(app, "_load_models_for_current_form") as load_mock,
        ):
            app._reload_pending_connection_models(force=True)

        load_mock.assert_called_once_with()
        assert app._connection_reload_pending is False
