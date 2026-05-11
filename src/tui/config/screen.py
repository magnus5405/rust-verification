# mypy: disable-error-code="attr-defined,arg-type,misc,assignment,no-any-return"
"""Configuration TUI for SDK/model selection and connection checks."""

from __future__ import annotations

import time

from rich.markup import escape
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static

from src.models.config.log import log_to_file as _log
from src.models.model_interface import (
    ConfigChatSessionEvent,
    ConfigModelInterface,
    ConfigSessionEventKind,
)
from src.tui.common.boot_overlay import BootOverlay
from src.tui.common.navigation import close_or_return_home
from src.tui.config import actions
from src.tui.config.services.config_loader import load_flat_runtime_config, load_screen_settings
from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry
from src.tui.config.services.settings_persistence import (
    delete_provider_preferences,
    save_provider_preferences,
)
from src.tui.config.state import ConfigScreenState
from src.tui.config.widgets.model_select import ModelSelect
from src.tui.config.widgets.reasoning_select import ReasoningSelect
from src.tui.config.widgets.sdk_credentials_form import SdkCredentialsForm
from src.tui.config.widgets.sdk_select import SdkSelect
from src.tui.config.widgets.settings_actions import SettingsActions
from src.tui.config.widgets.test_chat_input import TestChatInput
from src.tui.config.widgets.test_chat_log import TestChatLog
from src.tui.models import ResolvedProviderConfig

_CONFIG_BINDINGS = [
    Binding("ctrl+q", "quit", "Menu", priority=True),
    Binding("ctrl+s", "save_profile", "Save", priority=True),
    Binding("ctrl+delete", "delete_profile", "Delete profile", priority=True),
    Binding("enter", "send_message", "Send message", priority=True),
]

_PROVIDER_TYPES = {"copilot", "ollama", "openai", "anthropic", "openai-compatible"}
_BASE_URL_PROVIDER_TYPES = {"ollama", "openai-compatible"}
_DEFAULT_PROVIDER_ID = "default"
_LOAD_MODELS_LABEL = "Load models"
_LOADING_MODELS_LABEL = "Loading..."
_MODEL_SELECT_PROMPT = "Select model"
_CONNECTION_DETAIL_INPUT_IDS = {"sdk-api-key", "provider-base-url"}
_CONNECTION_RELOAD_DELAY = 0.5


class SDKConfigurationView:
    """Interactive TUI for configuring SDK model settings and test chat."""

    TITLE = "Agent Configuration"
    BINDINGS = _CONFIG_BINDINGS

    CSS = """
    #config-row {
        height: auto;
        padding: 0 1 0 1;
        align: left middle;
    }
    #sdk-select-field, #model-select-field, #reasoning-select-field {
        width: 1fr;
        height: auto;
    }
    #sdk-select-field, #model-select-field {
        margin-right: 1;
    }
    #profile-select-label, #model-select-label, #reasoning-select-label {
        width: 1fr;
        padding-top: 1;
        content-align: center middle;
        text-align: center;
    }
    #sdk-select, #model-select, #reasoning-select {
        width: 1fr;
    }
    #credentials-form {
        padding: 0 2;
        height: auto;
    }
    #provider-token-base-url-row, #provider-profile-row {
        height: auto;
    }
    #provider-token-base-url-row {
        align: center middle;
    }
    #provider-profile-row {
        align: center middle;
    }
    #api-key-field, #base-url-field {
        width: 1fr;
        height: auto;
    }
    #api-key-field {
        margin-right: 1;
    }
    #credentials-form.base-url-hidden #api-key-field {
        margin-right: 0;
    }
    #base-url-field {
        margin-left: 1;
    }
    #credentials-form.base-url-hidden #base-url-field {
        display: none;
    }
    #provider-id-field {
        width: 2fr;
        height: auto;
        margin-right: 1;
    }
    #provider-type-field {
        width: 1fr;
        height: auto;
        margin: 0 1;
    }
    #provider-wire-api-field {
        width: 1fr;
        height: auto;
        margin-left: 1;
    }
    #subagent-profile-field {
        width: 1fr;
        height: auto;
        margin-left: 1;
    }
    #provider-id-label, #provider-type-label, #provider-wire-api-label,
    #subagent-profile-label, #sdk-api-key-label, #provider-base-url-label {
        width: 1fr;
        padding-top: 1;
        content-align: center middle;
        text-align: center;
    }
    #provider-id {
        width: 1fr;
    }
    #provider-type {
        width: 1fr;
    }
    #sdk-api-key {
        margin-top: 0;
    }
    #provider-base-url {
        width: 1fr;
        margin-top: 0;
    }
    #load-models-btn {
        width: 16;
        margin-left: 1;
        margin-top: 2;
    }
    #provider-wire-api {
        width: 1fr;
    }
    #subagent-profile {
        width: 1fr;
    }
    #actions-row {
        padding: 1 2 0 2;
        height: auto;
        align: center middle;
    }
    #actions-buttons-row {
        height: auto;
        align: center middle;
    }
    #save-btn {
        margin-right: 1;
    }
    #delete-provider-btn {
        margin-left: 1;
    }
    #save-hint {
        width: 1fr;
        padding: 1 0 0 0;
        content-align: center middle;
        text-align: center;
    }
    #chat-container {
        height: 1fr;
        padding: 0 2;
    }
    .user-msg {
        margin: 1 0 0 0;
    }
    .assistant-msg {
        margin: 0 0 0 0;
    }
    .meta-msg {
        margin: 0 0 1 0;
        color: $text-muted;
    }
    #chat-input {
        margin: 0 2 1 2;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._provider_registry = AgentConfigProviderRegistry()
        self._provider: ConfigModelInterface | None = None
        self.state = ConfigScreenState()
        self._syncing_credentials = False
        self._connection_reload_pending = False
        self._connection_reload_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="config-row"):
            with Vertical(id="sdk-select-field"):
                yield Label("Profile", id="profile-select-label")
                yield SdkSelect()
            with Vertical(id="model-select-field"):
                yield Label("Model", id="model-select-label")
                yield ModelSelect()
            with Vertical(id="reasoning-select-field"):
                yield Label("Reasoning Level", id="reasoning-select-label")
                yield ReasoningSelect()
        yield SdkCredentialsForm(id="credentials-form")
        yield SettingsActions(id="actions-row")
        yield TestChatLog()
        yield TestChatInput()
        yield Footer()
        yield BootOverlay("Loading profiles...")

    async def on_mount(self) -> None:
        self._boot()

    def _boot_overlay(self) -> BootOverlay:
        return self.query_one("#boot-overlay", BootOverlay)

    def _set_boot_message(self, message: str) -> None:
        self._boot_overlay().set_message(message)

    def _hide_boot_overlay(self) -> None:
        self._boot_overlay().hide()

    def _current_api_label(self) -> str:
        active = self.state.resolved_settings.providers.get(self.state.selected_sdk)
        legacy = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
        provider_type = active.type if active else self.state.selected_sdk
        if active is None and legacy is not None:
            provider_type = "copilot"
        return self._api_label_for_provider_type(provider_type)

    def _api_label_for_provider_type(self, provider_type: str) -> str:
        if provider_type == "copilot":
            return "GitHub Copilot token"
        if provider_type == "ollama":
            return "Ollama API key"
        if provider_type == "openai":
            return "OpenAI API key"
        if provider_type == "anthropic":
            return "Anthropic API key"
        return "Provider API key"

    def _provider_type_needs_base_url(self, provider_type: str) -> bool:
        return provider_type in _BASE_URL_PROVIDER_TYPES

    def _sync_provider_field_visibility(self) -> None:
        provider_type = self._current_provider_type()
        show_base_url = self._provider_type_needs_base_url(provider_type)
        form = self.query_one("#credentials-form", SdkCredentialsForm)
        form.set_class(not show_base_url, "base-url-hidden")
        self.query_one("#provider-base-url", Input).disabled = not show_base_url

    def _sync_subagent_profile_select(self, active: ResolvedProviderConfig | None) -> None:
        select = self.query_one("#subagent-profile", Select)
        provider_ids = sorted(self.state.resolved_settings.providers)
        options = [("Use same profile", "")]
        options.extend((profile_id, profile_id) for profile_id in provider_ids)
        select.set_options(options)
        select.disabled = False
        subagent_profile_id = active.subagent_profile_id if active else None
        select.value = subagent_profile_id if subagent_profile_id in provider_ids else ""

    def _sync_credentials_form(self) -> None:
        self._syncing_credentials = True
        try:
            active = self.state.resolved_settings.providers.get(self.state.selected_sdk)
            legacy = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
            self.query_one("#sdk-api-key-label", Label).update(self._current_api_label())
            self.query_one("#provider-id", Input).value = self.state.selected_sdk
            provider_type_select = self.query_one("#provider-type", Select)
            provider_type = active.type if active else self.state.selected_sdk
            if provider_type not in _PROVIDER_TYPES:
                provider_type = "openai-compatible"
            provider_type_select.value = provider_type
            api_key_input = self.query_one("#sdk-api-key", Input)
            api_key_input.value = active.api_key if active else (legacy.api_key if legacy else "")
            self.query_one("#provider-base-url", Input).value = active.base_url if active else ""
            wire_api_select = self.query_one("#provider-wire-api", Select)
            wire_api_select.value = (active.wire_api if active and active.wire_api else "completions")
            self._sync_subagent_profile_select(active)
            self._sync_provider_field_visibility()
            self.query_one("#delete-provider-btn").disabled = (
                len(self.state.resolved_settings.providers) <= 1
            )
        finally:
            self._syncing_credentials = False

    def _refresh_sdk_select(self) -> None:
        sdk_select = self.query_one("#sdk-select", Select)
        sdk_options = self._provider_registry.list_sdks()
        sdk_select.set_options([(str(sdk.name), str(sdk.id)) for sdk in sdk_options])
        sdk_select.disabled = False
        valid = {sdk.id for sdk in sdk_options}
        selected = self.state.resolved_settings.selected_provider
        if selected in valid:
            self.state.selected_sdk = selected
        elif _DEFAULT_PROVIDER_ID in valid:
            self.state.selected_sdk = _DEFAULT_PROVIDER_ID
        elif sdk_options:
            self.state.selected_sdk = str(sdk_options[0].id)
        else:
            self.state.selected_sdk = _DEFAULT_PROVIDER_ID
        sdk_select.value = self.state.selected_sdk

    def _clear_model_choices(self) -> None:
        self.state.models_by_id = {}
        self.state.selected_model = None
        self.state.selected_reasoning = None
        model_select = self.query_one("#model-select", Select)
        model_select.set_options([])
        model_select.prompt = _MODEL_SELECT_PROMPT
        model_select.disabled = True
        self.query_one("#reasoning-select", Select).set_options([])
        self.query_one("#reasoning-select", Select).disabled = True
        self.query_one("#chat-input", Input).disabled = True
        self.query_one("#save-btn", Button).disabled = True

    def _set_load_models_loading(self, loading: bool) -> None:
        button = self.query_one("#load-models-btn", Button)
        button.disabled = loading
        button.label = _LOAD_MODELS_LABEL
        model_select = self.query_one("#model-select", Select)
        model_select.prompt = _LOADING_MODELS_LABEL if loading else _MODEL_SELECT_PROMPT

    def _stop_connection_reload_timer(self) -> None:
        timer = self._connection_reload_timer
        self._connection_reload_timer = None
        if timer is not None:
            timer.stop()

    def _cancel_pending_connection_reload(self) -> None:
        self._stop_connection_reload_timer()
        self._connection_reload_pending = False

    def _schedule_model_reload_for_connection_change(self) -> None:
        self._stop_connection_reload_timer()
        if not self._connection_reload_pending:
            self._clear_model_choices()
        self._connection_reload_pending = True
        self.state.session = None

    def _focused_connection_input_id(self) -> str | None:
        try:
            focused = self.app.focused
        except Exception:
            return None
        if isinstance(focused, Input) and focused.id in _CONNECTION_DETAIL_INPUT_IDS:
            return focused.id
        return None

    def _connection_details_match_loaded_profile(self) -> bool:
        try:
            api_key = self.query_one("#sdk-api-key", Input).value
            base_url = self.query_one("#provider-base-url", Input).value
        except Exception:
            return False
        return self._input_change_matches_loaded_profile(
            "sdk-api-key",
            api_key,
        ) and self._input_change_matches_loaded_profile(
            "provider-base-url",
            base_url,
        )

    def _queue_connection_reload_if_idle(self) -> None:
        if not self._connection_reload_pending:
            return
        if self._connection_details_match_loaded_profile():
            self._cancel_pending_connection_reload()
            return
        if self._focused_connection_input_id() is not None:
            return
        self._stop_connection_reload_timer()
        self._connection_reload_timer = self.set_timer(
            _CONNECTION_RELOAD_DELAY,
            self._reload_pending_connection_models,
            name="connection-reload",
        )

    def _reload_pending_connection_models(self, *, force: bool = False) -> None:
        self._connection_reload_timer = None
        if not self._connection_reload_pending:
            return
        if not force and self._focused_connection_input_id() is not None:
            return
        if self._connection_details_match_loaded_profile():
            self._cancel_pending_connection_reload()
            return
        self._cancel_pending_connection_reload()
        self._load_models_for_current_form()

    async def _load_models(self, active_config: ResolvedProviderConfig | None = None) -> None:
        assert self._provider is not None
        active_sdk = active_config or self.state.resolved_settings.providers.get(self.state.selected_sdk)
        legacy_sdk = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
        models = await self._provider.list_models()
        if not models:
            raise RuntimeError("No models were returned for this provider configuration.")
        self.state.models_by_id = {model.id: model for model in models}
        model_select = self.query_one("#model-select", Select)
        model_select.set_options([(str(model.name), str(model.id)) for model in models])
        model_select.disabled = False
        self.query_one("#save-btn", Button).disabled = False
        self.query_one("#chat-input", Input).disabled = False

        active_model = active_sdk.model if active_sdk else (legacy_sdk.model if legacy_sdk else "")
        if active_model and active_model in self.state.models_by_id:
            model_select.value = active_model
            self.state.selected_model = self.state.models_by_id[active_model]
            actions.update_reasoning_widget(self)
        elif models:
            first_model = models[0]
            model_select.value = first_model.id
            self.state.selected_model = first_model
            actions.update_reasoning_widget(self)

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        try:
            self._set_boot_message("Loading profiles...")
            self.state.persisted_settings, self.state.resolved_settings = load_screen_settings()
            self._refresh_sdk_select()
            self._sync_credentials_form()
            await self._activate_provider(self.state.selected_sdk)
        finally:
            self._hide_boot_overlay()

    async def _activate_provider(self, sdk_id: str) -> None:
        self._set_boot_message("Loading models...")
        old_provider = self._provider
        active = self.state.resolved_settings.providers.get(sdk_id)
        self._provider = self._provider_registry.create_provider(sdk_id)
        self.state.selected_sdk = sdk_id
        self.state.models_by_id = {}
        self.state.selected_model = None
        self.state.selected_reasoning = None
        self.state.session = None
        self._sync_credentials_form()

        if old_provider is not None:
            try:
                await old_provider.stop()
            except Exception:
                pass

        self._set_load_models_loading(True)
        try:
            await self._provider.start()
            await self._load_models(active)
        except Exception as exc:
            self._clear_model_choices()
            self.query_one("#chat-input", Input).disabled = True
            self.query_one("#save-btn").disabled = False
            self.notify(f"Model loading failed: {exc}", severity="error")
            _log(
                {
                    "event": "config_model_loading_failed",
                    "profile": sdk_id,
                    "error": str(exc),
                },
                source="config",
            )
        finally:
            self._set_load_models_loading(False)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "sdk-select":
            sdk_id = event.value if isinstance(event.value, str) else None
            if sdk_id and sdk_id != self.state.selected_sdk:
                self._switch_sdk(sdk_id)
            return

        if event.select.id == "model-select":
            model_id = event.value if isinstance(event.value, str) else None
            self.state.selected_model = self.state.models_by_id.get(model_id or "")
            self.state.session = None
            actions.update_reasoning_widget(self)
            _log(
                {
                    "event": "model_changed",
                    "sdk": self.state.selected_sdk,
                    "model": self.state.selected_model.id if self.state.selected_model else None,
                },
                source="config",
            )
            return

        if event.select.id == "reasoning-select":
            self.state.selected_reasoning = event.value if isinstance(event.value, str) else None
            self.state.session = None
            _log(
                {
                    "event": "reasoning_changed",
                    "sdk": self.state.selected_sdk,
                    "reasoning_effort": self.state.selected_reasoning,
                },
                source="config",
            )
            return

        if event.select.id == "provider-type":
            if self._syncing_credentials or not event.select.has_focus:
                return
            provider_type = self._current_provider_type()
            self.query_one("#sdk-api-key-label", Label).update(
                self._api_label_for_provider_type(provider_type)
            )
            self._sync_provider_field_visibility()
            self._clear_model_choices()
            self.state.session = None
            return

        if event.select.id == "provider-wire-api":
            if self._syncing_credentials or not event.select.has_focus:
                return
            self._clear_model_choices()
            self.state.session = None
            return

        if event.select.id == "subagent-profile":
            if self._syncing_credentials:
                return
            self.state.session = None
            return

    @work(exclusive=True, group="sdk")
    async def _switch_sdk(self, sdk_id: str) -> None:
        self._cancel_pending_connection_reload()
        self.query_one("#model-select", Select).disabled = True
        self.query_one("#reasoning-select", Select).disabled = True
        self.query_one("#chat-input", Input).disabled = True
        self.query_one("#save-btn").disabled = True
        self.query_one("#delete-provider-btn").disabled = True
        await self._activate_provider(sdk_id)

    @work(exclusive=True, group="sdk")
    async def _load_models_for_current_form(self) -> None:
        self._cancel_pending_connection_reload()
        provider_id = self._current_provider_id()
        provider_config = self._current_provider_config()
        old_provider = self._provider
        self._provider = self._provider_registry.create_provider_from_config(
            provider_id,
            provider_config,
        )
        self.state.selected_sdk = provider_id
        self.state.session = None
        self._clear_model_choices()
        self._set_load_models_loading(True)

        if old_provider is not None:
            try:
                await old_provider.stop()
            except Exception:
                pass

        try:
            await self._provider.start()
            await self._load_models(provider_config)
        except Exception as exc:
            self._clear_model_choices()
            self.notify(f"Model loading failed: {exc}", severity="error")
            return
        finally:
            self._set_load_models_loading(False)

        self.notify("Loaded provider models")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "chat-input":
            self.refresh_bindings()
            return

        if event.input.id == "provider-id":
            self.refresh_bindings()
            return

        if event.input.id in _CONNECTION_DETAIL_INPUT_IDS:
            input_id = event.input.id or ""
            matches_loaded = self._input_change_matches_loaded_profile(input_id, event.value)
            if self._syncing_credentials or (
                matches_loaded
                and (
                    not self._connection_reload_pending
                    or self._connection_details_match_loaded_profile()
                )
            ):
                self._cancel_pending_connection_reload()
                return
            self._schedule_model_reload_for_connection_change()
            self.refresh_bindings()

    def on_input_blurred(self, event: Input.Blurred) -> None:
        if event.input.id in _CONNECTION_DETAIL_INPUT_IDS:
            self.call_after_refresh(self._queue_connection_reload_if_idle)

    def _current_model_id(self) -> str:
        return self.state.selected_model.id if self.state.selected_model else ""

    def _current_provider_id(self) -> str:
        raw = self.query_one("#provider-id", Input).value.strip()
        return raw or self.state.selected_sdk or _DEFAULT_PROVIDER_ID

    def _current_provider_type(self) -> str:
        value = self.query_one("#provider-type", Select).value
        return value if isinstance(value, str) and value else "copilot"

    def _current_wire_api(self) -> str:
        value = self.query_one("#provider-wire-api", Select).value
        return value if isinstance(value, str) and value else "completions"

    def _current_base_url(self) -> str:
        if not self._provider_type_needs_base_url(self._current_provider_type()):
            return ""
        return self.query_one("#provider-base-url", Input).value.strip()

    def _current_subagent_profile_id(self) -> str | None:
        value = self.query_one("#subagent-profile", Select).value
        return value if isinstance(value, str) and value else None

    def _current_provider_config(self) -> ResolvedProviderConfig:
        return ResolvedProviderConfig(
            provider_id=self._current_provider_id(),
            type=self._current_provider_type(),
            enabled=True,
            api_key=actions.current_api_key(self),
            base_url=self._current_base_url(),
            model=self._current_model_id(),
            reasoning_effort=self.state.selected_reasoning or "",
            subagent_profile_id=self._current_subagent_profile_id(),
            wire_api=self._current_wire_api(),
        )

    def _input_change_matches_loaded_profile(self, input_id: str, value: str) -> bool:
        active = self.state.resolved_settings.providers.get(self.state.selected_sdk)
        legacy = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
        if input_id == "provider-id":
            return value == self.state.selected_sdk
        if input_id == "sdk-api-key":
            return value == (active.api_key if active else (legacy.api_key if legacy else ""))
        if input_id == "provider-base-url":
            return value == (active.base_url if active else "")
        return False

    def _delete_current_profile(self) -> None:
        if len(self.state.resolved_settings.providers) <= 1:
            self.notify("At least one provider profile is required.", severity="warning")
            return
        self.state.persisted_settings = delete_provider_preferences(
            self.state.selected_sdk,
            settings=self.state.persisted_settings,
        )
        self.state.persisted_settings, self.state.resolved_settings = load_screen_settings()
        self.notify("Deleted provider profile")
        self._refresh_sdk_select()
        self._switch_sdk(self.state.resolved_settings.selected_provider)

    def _save_current_profile(self) -> None:
        model_id = self._current_model_id()
        if not model_id:
            self.notify("Select a model first.", severity="warning")
            return

        active_config = load_flat_runtime_config()
        supports_reasoning = bool(
            self.state.selected_model and self.state.selected_model.supported_reasoning_efforts
        )
        reasoning_to_save = self.state.selected_reasoning if supports_reasoning else None
        provider_id = self._current_provider_id()
        self.state.persisted_settings = save_provider_preferences(
            provider_id,
            provider_type=self._current_provider_type(),
            model_id=model_id,
            reasoning_effort=reasoning_to_save,
            clear_reasoning_effort=not supports_reasoning,
            api_key=actions.current_api_key(self),
            base_url=self._current_base_url(),
            wire_api=self._current_wire_api(),
            subagent_profile_id=self._current_subagent_profile_id(),
            verification_method=str(active_config.get("verification_method", "aeneas")),
            selected_provider=provider_id,
            settings=self.state.persisted_settings,
        )
        self.state.persisted_settings, self.state.resolved_settings = load_screen_settings()
        self.notify("Saved provider profile")
        self._refresh_sdk_select()
        _log(
            {
                "event": "config_saved",
                "provider": provider_id,
                "model": model_id,
                "reasoning_effort": reasoning_to_save,
            },
            source="config",
        )
        self._switch_sdk(provider_id)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "load-models-btn":
            self._load_models_for_current_form()
            return

        if event.button.id == "delete-provider-btn":
            self._delete_current_profile()
            return

        if event.button.id != "save-btn":
            return

        self._save_current_profile()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id in _CONNECTION_DETAIL_INPUT_IDS:
            self._reload_pending_connection_models(force=True)
            return
        if event.input.id != "chat-input":
            return
        self._request_send_message(event.value)

    async def on_key(self, event: events.Key) -> None:
        if event.key != "ctrl+q":
            return
        event.stop()
        await self.action_quit()

    def _request_send_message(self, value: str | None = None) -> None:
        chat_input = self.query_one("#chat-input", Input)
        text = (chat_input.value if value is None else value).strip()
        if not text or self.state.busy:
            return
        if not self._current_model_id():
            self.notify("Select a model first.", severity="warning")
            return
        chat_input.value = ""
        self.refresh_bindings()
        self._do_send(text)

    def action_send_message(self) -> None:
        self._request_send_message()

    def action_save_profile(self) -> None:
        self._save_current_profile()

    def action_delete_profile(self) -> None:
        self._delete_current_profile()

    @work(exclusive=True, group="chat")
    async def _do_send(self, prompt: str) -> None:
        self.state.busy = True
        chat_input = self.query_one("#chat-input", Input)
        chat_input.disabled = True
        container = self.query_one("#chat-container", TestChatLog)
        await container.mount(
            Static(f"[bold cyan]You:[/bold cyan] {escape(prompt)}", classes="user-msg")
        )
        container.scroll_end(animate=False)

        if not self.state.session:
            try:
                if self._provider is None:
                    raise RuntimeError("No SDK provider is active")
                self.state.session = await self._provider.create_chat_session(
                    self._current_model_id(),
                    self.state.selected_reasoning,
                )
                self.state.session.on_event(self._on_stream_event)
            except Exception as exc:
                await container.mount(
                    Static(f"[red]Session error: {escape(str(exc))}[/red]", classes="assistant-msg")
                )
                container.scroll_end(animate=False)
                self.state.busy = False
                chat_input.disabled = False
                self.refresh_bindings()
                return

        widget = Static("\n[bold green]Agent:[/bold green] [dim].[/dim]", classes="assistant-msg")
        await container.mount(widget)
        container.scroll_end(animate=False)
        self.state.streaming_widget = widget
        self.state.response_buffer = []
        self.state.got_first_token = False
        self.state.dot_count = 0
        self.state.dot_timer = self.set_interval(0.4, self._animate_dots)
        chat_started = time.monotonic()
        self.state.input_tokens = 0
        self.state.output_tokens = 0

        try:
            await self.state.session.send_and_wait(prompt)
        except Exception as exc:
            widget.update(f"\n[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]")
        finally:
            elapsed = time.monotonic() - chat_started
            if self.state.dot_timer:
                self.state.dot_timer.stop()
                self.state.dot_timer = None
            await container.mount(
                Static(
                    f"[dim]{elapsed:.1f}s · {self.state.input_tokens:d} -> "
                    f"{self.state.output_tokens:d} tokens[/dim]",
                    classes="meta-msg",
                )
            )
            self.state.streaming_widget = None
            self.state.busy = False
            chat_input.disabled = False
            chat_input.focus()
            self.refresh_bindings()
            container.scroll_end(animate=False)

    def _animate_dots(self) -> None:
        if self.state.got_first_token or not self.state.streaming_widget:
            return
        self.state.dot_count = (self.state.dot_count + 1) % 5
        count = self.state.dot_count + 1 if self.state.dot_count < 3 else 5 - self.state.dot_count
        self.state.streaming_widget.update(
            f"[bold green]Agent:[/bold green] [dim]{'.' * count}[/dim]"
        )

    def _on_stream_event(self, event: ConfigChatSessionEvent) -> None:
        if event.kind == ConfigSessionEventKind.USAGE:
            self.state.input_tokens += event.input_tokens
            self.state.output_tokens += event.output_tokens
            return
        if event.kind == ConfigSessionEventKind.MESSAGE_DELTA and self.state.streaming_widget:
            if not self.state.got_first_token:
                self.state.got_first_token = True
                if self.state.dot_timer:
                    self.state.dot_timer.stop()
                    self.state.dot_timer = None
            self.state.response_buffer.append(event.delta_content)
            full = "".join(self.state.response_buffer)
            self.state.streaming_widget.update(f"\n[bold green]Agent:[/bold green] {escape(full)}")
            try:
                self.query_one("#chat-container", TestChatLog).scroll_end(animate=False)
            except Exception:
                return

    async def action_quit(self) -> None:
        _log({"event": "tui_quit"}, source="config")
        if self._provider is not None:
            try:
                await self._provider.stop()
            except Exception:
                pass
        await close_or_return_home(self)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "send_message":
            focused = self.app.focused
            if not isinstance(focused, Input) or focused.id != "chat-input":
                return False
            return (
                bool(focused.value.strip())
                and not self.state.busy
                and bool(self._current_model_id())
            )
        return True


class SDKConfigurationScreen(SDKConfigurationView, Screen[None]):
    """Launcher-hosted configuration TUI screen."""

    CSS = SDKConfigurationView.CSS
    BINDINGS = _CONFIG_BINDINGS


class SDKConfiguration(SDKConfigurationView, App[None]):
    """Standalone configuration TUI app."""

    CSS = SDKConfigurationView.CSS
    BINDINGS = _CONFIG_BINDINGS
