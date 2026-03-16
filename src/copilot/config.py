"""Copilot Configuration — model/reasoning config and interactive chat TUI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

# Load environment variables from .env file to get GITHUB_TOKEN
try:
    from dotenv import load_dotenv
    load_dotenv(str(Path(__file__).parent.parent.parent / ".env"))
except ImportError:
    pass

import json
import time
import urllib.request
import yaml
import os
from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import Header, Footer, Select, Input, Static, Button, Label, LoadingIndicator
from textual import work
from textual.timer import Timer

from copilot import CopilotClient, ModelInfo, PermissionHandler
from copilot.generated.session_events import SessionEventType

try:
    from src.copilot.log import log_to_file as _log
except ModuleNotFoundError:
    # Support running this file directly: `python src/copilot/config.py`
    from log import log_to_file as _log  # type: ignore[import-not-found,no-redef]

# Path for local configuration file
CONFIG_PATH = Path(__file__).parent / "config.yaml"

# Load configuration from file
def _load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f) or {}
    return {}

# Save configuration to file
def _save_config(model_id: str, reasoning_effort: str | None = None) -> None:
    cfg: dict = {"model": model_id}
    if isinstance(reasoning_effort, str):
        cfg["reasoning_effort"] = reasoning_effort
    with open(CONFIG_PATH, "w") as f:
        yaml.dump(cfg, f, default_flow_style=False)

class CopilotConfiguration(App):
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
        self._client: CopilotClient | None = None
        self._session: Any = None
        self._models: list[ModelInfo] = []
        self._selected_model: ModelInfo | None = None
        self._selected_reasoning: str | None = None
        self._streaming_widget: Static | None = None
        self._response_buf: list[str] = []
        self._busy = False
        self._dot_timer: Timer | None = None
        self._dot_count = 0
        self._got_first_token = False

    # Layout
    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Starting...", id="status-bar")
        with Horizontal(id="config-row"):
            yield Select([], prompt="Select model", id="model-select", disabled=True)
            yield Select([], prompt="N/A", id="reasoning-select", disabled=True)
            yield Button("Save Config", id="save-btn", variant="primary", disabled=True)
        with VerticalScroll(id="chat-container"):
            yield Static(
                "[dim]Select a model and save configuration, start chatting to test model and connection.[/dim]", id="welcome-msg"
            )
        yield Input(
            placeholder="Type a message and press Enter...", id="chat-input", disabled=True
        )
        yield Footer()
        with Container(id="boot-overlay"):
            with Vertical(id="boot-card"):
                yield LoadingIndicator()
                yield Label("Connecting to GitHub SDK...", id="boot-message")

    # Boot
    async def on_mount(self) -> None:
        self._boot()

    def _set_boot_message(self, message: str) -> None:
        """Update the full-screen boot loading message."""
        self.query_one("#boot-message", Label).update(message)

    def _hide_boot_overlay(self) -> None:
        """Hide the full-screen boot loading overlay after initialization."""
        self.query_one("#boot-overlay", Container).display = False

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        status = self.query_one("#status-bar", Static)
        try:
            self._set_boot_message("Checking GitHub token...")
            token = os.environ.get("GITHUB_TOKEN")
            if not token:
                status.update(
                    "[red]✘ GITHUB_TOKEN not found.[/red]  "
                    "Add it to [b].env[/b] in the project root."
                )
                return

            self._set_boot_message("Connecting to GitHub SDK...")
            try:
                self._client = CopilotClient({
                    "use_logged_in_user": False,
                    "github_token": token,
                })
                await self._client.start()
            except Exception as exc:
                status.update(f"[red]✘ Failed to start Copilot CLI: {escape(str(exc))}[/red]")
                return

            self._set_boot_message("Authenticating and loading username...")
            auth = await self._client.get_auth_status()
            if not auth.isAuthenticated:
                status.update(
                    "[red]✘ Not authenticated.[/red]  "
                    "Add GITHUB_TOKEN to .env  "
                )
                return
            user = auth.login or self._fetch_github_user(token) or "token"
            status.update(f"[green]\u2714[/green] Authenticated as [b]{escape(user)}[/b] via token")
            _log({"event": "tui_authenticated", "user": user}, source="config")

            self._set_boot_message("Loading model list and saved config...")
            models = await self._client.list_models()
            self._models = [m for m in models if not m.policy or m.policy.state != "disabled"]

            sel = self.query_one("#model-select", Select)
            sel.set_options([(f"{m.name}", m.id) for m in self._models])
            sel.disabled = False
            self.query_one("#save-btn", Button).disabled = False
            self.query_one("#chat-input", Input).disabled = False

            cfg = _load_config()
            saved_model = cfg.get("model")
            if saved_model and any(m.id == saved_model for m in self._models):
                sel.value = saved_model
        finally:
            self._hide_boot_overlay()

    @staticmethod
    def _fetch_github_user(token: str) -> str | None:
        """Fetch GitHub username using the PAT via REST API."""
        req = urllib.request.Request(
            "https://api.github.com/user",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data: dict = json.loads(resp.read())
                login = data.get("login")
                return str(login) if isinstance(login, str) else None
        except Exception:
            return None
    
    # Events
    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "model-select":
            mid = event.value
            if isinstance(mid, str):
                self._selected_model = next(
                    (m for m in self._models if m.id == mid), None
                )
            else:
                self._selected_model = None
            self._session = None
            self._update_reasoning()
            _log({
                "event": "model_changed",
                "model": self._selected_model.id if self._selected_model else None,
            }, source="config")
        elif event.select.id == "reasoning-select":
            v = event.value
            self._selected_reasoning = v if isinstance(v, str) else None
            self._session = None
            _log({
                "event": "reasoning_changed",
                "reasoning_effort": self._selected_reasoning,
            }, source="config")

    def _update_reasoning(self) -> None:
        rs = self.query_one("#reasoning-select", Select)
        m = self._selected_model
        if m and m.supported_reasoning_efforts:
            efforts = m.supported_reasoning_efforts
            rs.set_options([(e, e) for e in efforts])
            rs.disabled = False
            cfg = _load_config()
            saved = cfg.get("reasoning_effort")
            default = m.default_reasoning_effort
            if saved and saved in efforts:
                rs.value = saved
            elif default and default in efforts:
                rs.value = default
        else:
            rs.set_options([])
            rs.disabled = True
            self._selected_reasoning = None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save-btn":
            if not self._selected_model:
                self.notify("Select a model first.", severity="warning")
                return
            _save_config(self._selected_model.id, self._selected_reasoning)
            self.notify(f"Saved to {CONFIG_PATH.name}")
            _log({
                "event": "config_saved",
                "model": self._selected_model.id,
                "reasoning_effort": self._selected_reasoning,
            }, source="config")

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
        _log({
            "event": "chat_user_message",
            "model": self._selected_model.id if self._selected_model else None,
            "prompt": prompt,
        }, source="config")

        # Ensure session
        if not self._session:
            assert self._client is not None
            assert self._selected_model is not None
            try:
                session_cfg: dict = {
                    "model": self._selected_model.id,
                    "streaming": True,
                    "on_permission_request": PermissionHandler.approve_all,
                }
                if self._selected_reasoning:
                    session_cfg["reasoning_effort"] = self._selected_reasoning
                self._session = await self._client.create_session(session_cfg)  # type: ignore[arg-type]
                self._session.on(self._on_stream_event)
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
            assert self._session is not None
            await self._session.send_and_wait({"prompt": prompt})
        except Exception as exc:
            widget.update(
                f"[bold green]Copilot:[/bold green] [red]{escape(str(exc))}[/red]"
            )
            _log({
                "event": "chat_error",
                "model": self._selected_model.id if self._selected_model else None,
                "error": str(exc),
            }, source="config")
        finally:
            elapsed = time.monotonic() - self._chat_t0
            response_text = "".join(self._response_buf)
            _log({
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
            }, source="config")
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
        self._streaming_widget.update(
            f"[bold green]Copilot:[/bold green] [dim]{dots}[/dim]"
        )

    def _on_stream_event(self, event) -> None:
        if event.type == SessionEventType.ASSISTANT_USAGE:
            self._chat_input_tokens += int(getattr(event.data, "input_tokens", 0))
            self._chat_output_tokens += int(getattr(event.data, "output_tokens", 0))
        if (
            event.type == SessionEventType.ASSISTANT_MESSAGE_DELTA
            and self._streaming_widget
        ):
            if not self._got_first_token:
                self._got_first_token = True
                if self._dot_timer:
                    self._dot_timer.stop()
                    self._dot_timer = None
            self._response_buf.append(event.data.delta_content)
            full = "".join(self._response_buf)
            self._streaming_widget.update(
                f"[bold green]Copilot:[/bold green] {escape(full)}"
            )
            try:
                self.query_one("#chat-container", VerticalScroll).scroll_end(animate=False)
            except Exception:
                pass

    # Quit
    async def action_quit(self) -> None:
        _log({"event": "tui_quit"}, source="config")
        if self._client:
            try:
                await self._client.stop()
            except Exception:
                pass
        self.exit()

def main():
    CopilotConfiguration().run()

if __name__ == "__main__":
    main()
