"""Configuration TUI — interactive Textual app for model/reasoning selection and chat validation."""

from __future__ import annotations

import time
from typing import Any

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.timer import Timer
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    LoadingIndicator,
    Select,
    Static,
)
from textual import work

from src.agent.config import AgentConfigProviderRegistry, load_config, save_config
from src.agent.log import log_to_file as _log
from src.models.model_interface import (
    ConfigChatSessionEvent,
    ConfigSessionEventKind,
    ConfigModelInterface,
    ModelSelectionOption,
)


class SDKConfiguration(App):
    """Interactive TUI for configuring Copilot model and reasoning effort."""

    TITLE = "Agent Configuration"
    BINDINGS = [Binding("ctrl+q", "quit", "Quit")]

    CSS = """
    #status-bar {
        height: auto;
        padding: 0 2;
        background: $surface;
    }
    #config-row {
        height: auto;
        padding: 1 1;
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
        margin: 0 1;
    }
    #reasoning-select > SelectCurrent {
        background: $surface;
    }
    #save-btn {
        min-width: 16;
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
    Input > .input--placeholder {
        color: $text-muted;
    }
    Input.-no-text > .input--cursor {
        color: $text-muted;
        background: transparent;
    }
    #boot-overlay {
        position: absolute;
        width: 100%;
        height: 100%;
        align: center middle;
        background: $background;
    }
    #boot-card {
        width: auto;
        height: auto;
        min-width: 40;
        padding: 1 2;
        border: round $primary;
        background: $panel;
        layout: vertical;
        align-horizontal: center;
    }
    #boot-card LoadingIndicator {
        width: 100%;
        height: 3;
        content-align: center middle;
        text-align: center;
    }
    #boot-message {
        margin-top: 1;
        width: auto;
        height: 1;
        text-align: center;
        content-align: center middle;
        color: ansi_bright_white;
        text-style: bold;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._provider_registry = AgentConfigProviderRegistry()
        self._provider: ConfigModelInterface | None = None
        self._selected_sdk = "copilot"
        self._models_by_id: dict[str, ModelSelectionOption] = {}
        self._selected_model: ModelSelectionOption | None = None
        self._selected_reasoning: str | None = None
        self._streaming_widget: Static | None = None
        self._selected_verification_method: str | None = None
        self._response_buf: list[str] = []
        self._busy = False
        self._dot_timer: Timer | None = None
        self._dot_count = 0
        self._got_first_token = False
        self._session: Any = None

    # Layout
    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Starting...", id="status-bar")
        with Horizontal(id="config-row"):
            yield Select([], prompt="Select SDK", id="sdk-select", disabled=True)
            yield Select([], prompt="Select model", id="model-select", disabled=True)
            yield Select([], prompt="Select Verification method", id="verification-method-select", disabled=True)
            yield Select([], prompt="N/A", id="reasoning-select", disabled=True)
            yield Button("Save Config", id="save-btn", variant="primary", disabled=True)
        with VerticalScroll(id="chat-container"):
            yield Static(
                "[dim]Select a model and save configuration, start chatting to test model and connection.[/dim]",
                id="welcome-msg",
            )
        yield Input(placeholder="Type a message and press Enter...", id="chat-input", disabled=True)
        yield Footer()
        with Container(id="boot-overlay"):
            with Vertical(id="boot-card"):
                yield LoadingIndicator()
                yield Label("Connecting to backend...", id="boot-message")

    # Boot
    async def on_mount(self) -> None:
        self._boot()

    def _set_boot_message(self, message: str) -> None:
        """Update the full-screen boot loading message."""
        try:
            self.query_one("#boot-message", Label).update(message)
        except Exception:
            return

    def _hide_boot_overlay(self) -> None:
        """Hide the full-screen boot loading overlay after initialization."""
        try:
            self.query_one("#boot-overlay", Container).display = False
        except Exception:
            return

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        status = self.query_one("#status-bar", Static)
        try:
            cfg = load_config()
            
            verification_select = self.query_one("#verification-method-select", Select)
            verification_options = [("Hax", "hax"), ("Aeneas", "aeneas")]
            verification_select.set_options(verification_options)
            verification_select.disabled = False

            saved_verification = cfg.get("verification_method")
            valid_verification = {value for _, value in verification_options}
            self._selected_verification_method = (
                saved_verification if isinstance(saved_verification, str) and saved_verification in valid_verification else "hax"
            )
            verification_select.value = self._selected_verification_method
            
            sdk_select = self.query_one("#sdk-select", Select)
            sdk_options = self._provider_registry.list_sdks()
            sdk_select.set_options([(str(s.name), str(s.id)) for s in sdk_options])
            sdk_select.disabled = False

            sdk_value = cfg.get("selected_sdk")
            saved_sdk: str | None = sdk_value if isinstance(sdk_value, str) else None
            valid_sdks = {s.id for s in sdk_options}
            self._selected_sdk = saved_sdk if saved_sdk in valid_sdks else "copilot"
            sdk_select.value = self._selected_sdk

            self._provider = self._provider_registry.create_provider(self._selected_sdk)

            self._set_boot_message("Checking authentication...")
            try:
                assert self._provider is not None
                await self._provider.start()
            except EnvironmentError:
                status.update(
                    "[red]✘ GITHUB_TOKEN not found.[/red]  "
                    "Add it to [b].env[/b] in the project root."
                )
                return
            except Exception as exc:
                status.update(f"[red]✘ Failed to authenticate: {escape(str(exc))}[/red]")
                return

            self._set_boot_message("Fetching authenticated user...")
            assert self._provider is not None
            user = await self._provider.get_authenticated_user()
            user_display = user or "token"
            status.update(
                f"[green]✓[/green] Authenticated as [b]{escape(user_display)}[/b]"
                f" via [b]{escape(self._selected_sdk)}[/b]"
            )
            _log({"event": "tui_authenticated", "user": user_display}, source="config")

            self._set_boot_message("Loading available models...")
            cfg = load_config()
            saved_model_key = (
                "copilot_model" if self._selected_sdk == "copilot" else "opencode_model"
            )
            saved_model = cfg.get(saved_model_key)
            models = await self._provider.list_models()
            self._models_by_id = {m.id: m for m in models}
            self.query_one("#model-select", Select).set_options(
                [(str(m.name), str(m.id)) for m in models]
            )

            if not models:
                # Keep auth status visible even when the provider reports no models.
                self.query_one("#chat-input", Input).disabled = False
                return

            sel = self.query_one("#model-select", Select)
            sel.disabled = False
            self.query_one("#save-btn", Button).disabled = False
            self.query_one("#chat-input", Input).disabled = False

            if saved_model and any(m.id == saved_model for m in models):
                sel.value = saved_model
        finally:
            self._hide_boot_overlay()

    # Events
    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "sdk-select":
            sdk_id = event.value if isinstance(event.value, str) else None
            if sdk_id and sdk_id != self._selected_sdk:
                self._switch_sdk(sdk_id)
        elif event.select.id == "model-select":
            model_id = event.value if isinstance(event.value, str) else None
            self._selected_model = self._models_by_id.get(model_id or "")
            self._session = None
            self._update_reasoning()
            _log(
                {
                    "event": "model_changed",
                    "model": self._selected_model.id if self._selected_model else None,
                },
                source="config",
            )
        elif event.select.id == "reasoning-select":
            v = event.value
            self._selected_reasoning = v if isinstance(v, str) else None
            self._session = None
            _log(
                {"event": "reasoning_changed", "reasoning_effort": self._selected_reasoning},
                source="config",
            )
        elif event.select.id == "verification-method-select":
            v = event.value
            self._selected_verification_method = v if isinstance(v, str) else None
            _log(
                {
                    "event": "verification_method_changed",
                    "verification_method": self._selected_verification_method,
                },
                source="config",
            )
         

    def _update_reasoning(self) -> None:
        rs = self.query_one("#reasoning-select", Select)
        m = self._selected_model
        if m and hasattr(m, "supported_reasoning_efforts") and m.supported_reasoning_efforts:
            efforts = m.supported_reasoning_efforts
            rs.set_options([(e, e) for e in efforts])
            rs.disabled = False
            cfg = load_config()
            saved = cfg.get("copilot_reasoning_effort")
            default = m.default_reasoning_effort
            if saved and saved in efforts:
                rs.value = saved
            elif default and default in efforts:
                rs.value = default
        else:
            rs.set_options([])
            rs.disabled = True
            self._selected_reasoning = None
            self._selected_verification_method = None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save-btn":
            if not self._selected_model:
                self.notify("Select a model first.", severity="warning")
                return
            save_config(
                self._selected_model.id,
                self._selected_reasoning,
                sdk_id=self._selected_sdk,
                verification_method=self._selected_verification_method,
            )
            self.notify("Saved configuration")
            _log(
                {
                    "event": "config_saved",
                    "sdk": self._selected_sdk,
                    "model": self._selected_model.id,
                    "reasoning_effort": self._selected_reasoning,
                },
                source="config",
            )

    @work(exclusive=True, group="sdk")
    async def _switch_sdk(self, sdk_id: str) -> None:
        status = self.query_one("#status-bar", Static)
        model_select = self.query_one("#model-select", Select)
        reasoning_select = self.query_one("#reasoning-select", Select)
        save_button = self.query_one("#save-btn", Button)
        chat_input = self.query_one("#chat-input", Input)

        model_select.disabled = True
        model_select.set_options([])
        reasoning_select.disabled = True
        reasoning_select.set_options([])
        save_button.disabled = True
        chat_input.disabled = True

        old_provider = self._provider
        self._provider = self._provider_registry.create_provider(sdk_id)
        self._selected_sdk = sdk_id
        self._models_by_id = {}
        self._selected_model = None
        self._selected_reasoning = None
        self._session = None

        if old_provider is not None:
            try:
                await old_provider.stop()
            except Exception:
                pass

        try:
            await self._provider.start()
            user = await self._provider.get_authenticated_user()
            user_display = user or "token"
            status.update(
                f"[green]✓[/green] Authenticated as [b]{escape(user_display)}[/b]"
                f" via [b]{escape(self._selected_sdk)}[/b]"
            )

            models = await self._provider.list_models()
            self._models_by_id = {m.id: m for m in models}
            model_select.set_options([(str(m.name), str(m.id)) for m in models])
            if models:
                model_select.disabled = False
                save_button.disabled = False
                chat_input.disabled = False
            else:
                status.update(
                    f"[yellow]⚠ No models available for {escape(self._selected_sdk)}.[/yellow]"
                )
        except EnvironmentError:
            status.update(
                "[red]✘ GITHUB_TOKEN not found.[/red]  "
                "Add it to [b].env[/b] in the project root."
            )
        except Exception as exc:
            status.update(f"[red]✘ Failed to switch SDK: {escape(str(exc))}[/red]")

    # Chat input
    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text or self._busy:
            return
        if not self._selected_model:
            self.notify("Select a model first.", severity="warning")
            return
        event.input.value = ""
        self._do_send(text)

    @work(exclusive=True, group="chat")
    async def _do_send(self, prompt: str) -> None:
        self._busy = True
        inp = self.query_one("#chat-input", Input)
        inp.disabled = True
        container = self.query_one("#chat-container", VerticalScroll)

        # User bubble
        await container.mount(
            Static(f"[bold cyan]You:[/bold cyan] {escape(prompt)}", classes="user-msg")
        )
        container.scroll_end(animate=False)
        _log(
            {
                "event": "chat_user_message",
                "model": self._selected_model.id if self._selected_model else None,
                "prompt": prompt,
            },
            source="config",
        )

        # Ensure session
        if not self._session:
            try:
                if self._provider is None:
                    raise RuntimeError("No SDK provider is active")
                self._session = await self._provider.create_chat_session(
                    self._selected_model.id if self._selected_model else "",
                    self._selected_reasoning,
                )
                self._session.on_event(self._on_stream_event)
            except Exception as exc:
                await container.mount(
                    Static(
                        f"[red]Session error: {escape(str(exc))}[/red]",
                        classes="assistant-msg",
                    )
                )
                container.scroll_end(animate=False)
                self._busy = False
                inp.disabled = False
                return

        # Streaming widget with animated dots
        widget = Static(
            "[bold green]Agent:[/bold green] [dim].[/dim]",
            classes="assistant-msg",
        )

        await container.mount(widget)
        container.scroll_end(animate=False)
        self._streaming_widget = widget
        self._response_buf = []
        self._got_first_token = False
        self._dot_count = 0
        self._dot_timer = self.set_interval(0.4, self._animate_dots)  # type: ignore[assignment]
        self._chat_t0 = time.monotonic()
        self._chat_input_tokens = 0
        self._chat_output_tokens = 0

        try:
            if not self._session:
                return
            await self._session.send_and_wait(prompt)
        except Exception as exc:
            widget.update(f"[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]")
            _log(
                {
                    "event": "chat_error",
                    "model": self._selected_model.id if self._selected_model else None,
                    "error": str(exc),
                },
                source="config",
            )
        finally:
            elapsed = time.monotonic() - self._chat_t0
            response_text = "".join(self._response_buf)
            _log(
                {
                    "event": "chat_response",
                    "model": self._selected_model.id if self._selected_model else None,
                    "reasoning_effort": self._selected_reasoning,
                    "prompt": prompt,
                    "response": response_text,
                    "prompt_length": len(prompt),
                    "response_length": len(response_text),
                    "input_tokens": self._chat_input_tokens,
                    "output_tokens": self._chat_output_tokens,
                    "elapsed_seconds": round(elapsed, 3),
                },
                source="config",
            )
            if self._dot_timer:
                self._dot_timer.stop()
                self._dot_timer = None
            self._streaming_widget = None

            # Metadata line below response
            meta_parts = [f"{elapsed:.1f}s"]
            if self._chat_input_tokens or self._chat_output_tokens:
                meta_parts.append(
                    f"{self._chat_input_tokens:d} → {self._chat_output_tokens:d} tokens"
                )
            await container.mount(
                Static(
                    f"[dim]{' · '.join(meta_parts)}[/dim]",
                    classes="meta-msg",
                )
            )

            self._busy = False
            inp.disabled = False
            inp.focus()
            container.scroll_end(animate=False)

    def _animate_dots(self) -> None:
        """Cycle dots: . .. ... .. . etc."""
        if self._got_first_token or not self._streaming_widget:
            return
        self._dot_count = (self._dot_count + 1) % 5  # 0..4
        n = self._dot_count + 1 if self._dot_count < 3 else 5 - self._dot_count  # 1,2,3,2,1
        dots = "." * n
        self._streaming_widget.update(f"[bold green]Agent:[/bold green] [dim]{dots}[/dim]")

    def _on_stream_event(self, event: ConfigChatSessionEvent) -> None:
        if event.kind == ConfigSessionEventKind.USAGE:
            self._chat_input_tokens += event.input_tokens
            self._chat_output_tokens += event.output_tokens
        if event.kind == ConfigSessionEventKind.MESSAGE_DELTA and self._streaming_widget:
            if not self._got_first_token:
                self._got_first_token = True
                if self._dot_timer:
                    self._dot_timer.stop()
                    self._dot_timer = None
            self._response_buf.append(event.delta_content)
            full = "".join(self._response_buf)
            self._streaming_widget.update(f"[bold green]Agent:[/bold green] {escape(full)}")
            try:
                self.query_one("#chat-container", VerticalScroll).scroll_end(animate=False)
            except Exception:
                pass

    # Quit
    async def action_quit(self) -> None:
        _log({"event": "tui_quit"}, source="config")
        try:
            if self._provider is not None:
                await self._provider.stop()
        except Exception:
            pass
        self.exit()


def main() -> None:
    """Run the configuration TUI."""
    SDKConfiguration().run()


if __name__ == "__main__":
    main()
