"""Configuration TUI for SDK/model selection and connection checks."""

from __future__ import annotations

import time

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Footer, Header, Input, Label, Select, Static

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
from src.tui.config.services.settings_persistence import save_sdk_preferences
from src.tui.config.state import ConfigScreenState
from src.tui.config.widgets.connection_status import ConnectionStatus
from src.tui.config.widgets.model_select import ModelSelect
from src.tui.config.widgets.reasoning_select import ReasoningSelect
from src.tui.config.widgets.sdk_credentials_form import SdkCredentialsForm
from src.tui.config.widgets.sdk_select import SdkSelect
from src.tui.config.widgets.settings_actions import SettingsActions
from src.tui.config.widgets.test_chat_input import TestChatInput
from src.tui.config.widgets.test_chat_log import TestChatLog

_CONFIG_BINDINGS = [
    Binding("q", "quit", "Menu", priority=True),
    Binding("q", "quit", "Menu"),
    Binding("ctrl+q", "quit", "Menu"),
    Binding("enter", "send_message", "Send message", priority=True),
]


class SDKConfigurationView:
    """Interactive TUI for configuring SDK model settings and test chat."""

    TITLE = "Agent Configuration"
    BINDINGS = _CONFIG_BINDINGS

    CSS = """
    #config-row {
        height: auto;
        padding: 1 1 0 1;
        align: left middle;
    }
    #sdk-select {
        width: 28;
        margin-right: 1;
    }
    #model-select {
        width: 1fr;
    }
    #reasoning-select {
        width: 26;
        margin-left: 1;
    }
    #credentials-form {
        padding: 0 2;
        height: auto;
    }
    #sdk-api-key-label {
        width: 1fr;
        padding-top: 1;
        content-align: center middle;
        text-align: center;
    }
    #sdk-api-key {
        margin-top: 0;
    }
    #actions-row {
        padding: 1 2 0 2;
        height: auto;
        align: left middle;
    }
    #save-hint {
        width: 1fr;
        padding: 1;
        content-align: left middle;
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

    def compose(self) -> ComposeResult:
        yield Header()
        yield ConnectionStatus("Starting...")
        with Horizontal(id="config-row"):
            yield SdkSelect()
            yield ModelSelect()
            yield ReasoningSelect()
        yield SdkCredentialsForm(id="credentials-form")
        yield SettingsActions(id="actions-row")
        yield TestChatLog()
        yield TestChatInput()
        yield Footer()
        yield BootOverlay("Connecting to backend...")

    async def on_mount(self) -> None:
        self._boot()

    def _status(self) -> ConnectionStatus:
        return self.query_one("#status-bar", ConnectionStatus)

    def _boot_overlay(self) -> BootOverlay:
        return self.query_one("#boot-overlay", BootOverlay)

    def _set_boot_message(self, message: str) -> None:
        self._boot_overlay().set_message(message)

    def _hide_boot_overlay(self) -> None:
        self._boot_overlay().hide()

    def _current_api_label(self) -> str:
        if self.state.selected_sdk == "copilot":
            return "GitHub Copilot token"
        if self.state.selected_sdk == "opencode":
            return "OpenCode API key"
        return "SDK credential"

    def _sync_credentials_form(self) -> None:
        self.query_one("#sdk-api-key-label", Label).update(self._current_api_label())
        active = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
        api_key_input = self.query_one("#sdk-api-key", Input)
        api_key_input.value = active.api_key if active else ""

    def _refresh_sdk_select(self) -> None:
        sdk_select = self.query_one("#sdk-select", Select)
        sdk_options = self._provider_registry.list_sdks()
        sdk_select.set_options([(str(sdk.name), str(sdk.id)) for sdk in sdk_options])
        sdk_select.disabled = False
        valid = {sdk.id for sdk in sdk_options}
        selected = self.state.resolved_settings.selected_sdk
        self.state.selected_sdk = selected if selected in valid else "copilot"
        sdk_select.value = self.state.selected_sdk

    async def _load_models(self) -> None:
        assert self._provider is not None
        active_sdk = self.state.resolved_settings.sdks.get(self.state.selected_sdk)
        models = await self._provider.list_models()
        self.state.models_by_id = {model.id: model for model in models}
        model_select = self.query_one("#model-select", Select)
        model_select.set_options([(str(model.name), str(model.id)) for model in models])
        model_select.disabled = not bool(models)
        self.query_one("#save-btn").disabled = False
        self.query_one("#chat-input", Input).disabled = (
            not bool(models) and self.state.selected_sdk != "copilot"
        )

        if active_sdk and active_sdk.model and active_sdk.model in self.state.models_by_id:
            model_select.value = active_sdk.model
            self.state.selected_model = self.state.models_by_id[active_sdk.model]
            actions.update_reasoning_widget(self)
        elif models:
            first_model = models[0]
            model_select.value = first_model.id
            self.state.selected_model = first_model
            actions.update_reasoning_widget(self)

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        try:
            self.state.persisted_settings, self.state.resolved_settings = load_screen_settings()
            self._refresh_sdk_select()
            self._sync_credentials_form()
            await self._activate_provider(self.state.selected_sdk)
        finally:
            self._hide_boot_overlay()

    async def _activate_provider(self, sdk_id: str) -> None:
        self._set_boot_message("Checking authentication...")
        status = self._status()
        old_provider = self._provider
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

        try:
            await self._provider.start()
        except EnvironmentError as exc:
            status.update(f"[red]✘ {escape(str(exc))}[/red]")
            self.query_one("#chat-input", Input).disabled = True
            self.query_one("#save-btn").disabled = False
            return
        except Exception as exc:
            status.update(f"[yellow]⚠ {escape(str(exc))}[/yellow]")
            self.query_one("#chat-input", Input).disabled = True
            self.query_one("#save-btn").disabled = False
            return

        user = await self._provider.get_authenticated_user()
        user_display = user or "token"
        status.update(
            f"[green]✓[/green] Authenticated as [b]{escape(user_display)}[/b] "
            f"via [b]{escape(sdk_id)}[/b]"
        )
        _log({"event": "tui_authenticated", "user": user_display, "sdk": sdk_id}, source="config")
        self._set_boot_message("Loading available models...")
        await self._load_models()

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

    @work(exclusive=True, group="sdk")
    async def _switch_sdk(self, sdk_id: str) -> None:
        self.query_one("#model-select", Select).disabled = True
        self.query_one("#reasoning-select", Select).disabled = True
        self.query_one("#chat-input", Input).disabled = True
        self.query_one("#save-btn").disabled = True
        await self._activate_provider(sdk_id)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "chat-input":
            self.refresh_bindings()

    def on_button_pressed(self, event) -> None:
        if event.button.id != "save-btn":
            return
        if not self.state.selected_model:
            self.notify("Select a model first.", severity="warning")
            return

        active_config = load_flat_runtime_config()
        supports_reasoning = bool(self.state.selected_model.supported_reasoning_efforts)
        reasoning_to_save = self.state.selected_reasoning if supports_reasoning else None
        self.state.persisted_settings = save_sdk_preferences(
            self.state.selected_sdk,
            model_id=self.state.selected_model.id,
            reasoning_effort=reasoning_to_save,
            clear_reasoning_effort=not supports_reasoning,
            api_key=actions.current_api_key(self),
            verification_method=str(active_config.get("verification_method", "aeneas")),
            selected_sdk=self.state.selected_sdk,
            settings=self.state.persisted_settings,
        )
        self.state.persisted_settings, self.state.resolved_settings = load_screen_settings()
        self.notify("Saved configuration")
        _log(
            {
                "event": "config_saved",
                "sdk": self.state.selected_sdk,
                "model": self.state.selected_model.id,
                "reasoning_effort": reasoning_to_save,
            },
            source="config",
        )
        self._switch_sdk(self.state.selected_sdk)

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "chat-input":
            return
        self._request_send_message(event.value)

    def _request_send_message(self, value: str | None = None) -> None:
        chat_input = self.query_one("#chat-input", Input)
        text = (chat_input.value if value is None else value).strip()
        if not text or self.state.busy:
            return
        if not self.state.selected_model:
            self.notify("Select a model first.", severity="warning")
            return
        chat_input.value = ""
        self.refresh_bindings()
        self._do_send(text)

    def action_send_message(self) -> None:
        self._request_send_message()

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
                    self.state.selected_model.id if self.state.selected_model else "",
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

        widget = Static("[bold green]Agent:[/bold green] [dim].[/dim]", classes="assistant-msg")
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
            widget.update(f"[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]")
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
            self.state.streaming_widget.update(f"[bold green]Agent:[/bold green] {escape(full)}")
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
                and self.state.selected_model is not None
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
