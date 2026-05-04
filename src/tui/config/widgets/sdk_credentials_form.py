"""Credential form for the configuration TUI."""

from typing import Any, cast

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.events import Key
from textual.widgets import Button, Input, Label, Select


class ShortcutInput(Input):
    """Input that lets config-screen global shortcuts win while focused."""

    def on_key(self, event: Key) -> None:
        screen = cast(Any, self.screen)
        if event.key == "q":
            event.stop()
            self.screen.run_worker(screen.action_quit())
        elif event.key == "ctrl+s":
            event.stop()
            screen.action_save_profile()
        elif event.key == "ctrl+delete":
            event.stop()
            screen.action_delete_profile()


class SdkCredentialsForm(Vertical):
    """Provider profile fields used by the configuration TUI."""

    def compose(self) -> ComposeResult:
        with Horizontal(id="provider-profile-row"):
            with Vertical(id="provider-id-field"):
                yield Label("Profile", id="provider-id-label")
                yield ShortcutInput(placeholder="provider id", id="provider-id")
            with Vertical(id="provider-type-field"):
                yield Label("Type", id="provider-type-label")
                yield Select(
                    [
                        ("GitHub Copilot", "copilot"),
                        ("Ollama", "ollama"),
                        ("OpenAI", "openai"),
                        ("Anthropic", "anthropic"),
                        ("OpenAI-compatible", "openai-compatible"),
                    ],
                    id="provider-type",
                )
            with Vertical(id="provider-wire-api-field"):
                yield Label("Wire API", id="provider-wire-api-label")
                yield Select(
                    [
                        ("Completions", "completions"),
                        ("Responses", "responses"),
                    ],
                    id="provider-wire-api",
                )
            with Vertical(id="subagent-profile-field"):
                yield Label("Subagent profile", id="subagent-profile-label")
                yield Select([], id="subagent-profile")

        with Horizontal(id="provider-token-base-url-row"):
            with Vertical(id="api-key-field"):
                yield Label("GitHub Copilot token", id="sdk-api-key-label")
                yield ShortcutInput(
                    placeholder="(optional) Paste token or leave blank for .env fallback",
                    password=True,
                    id="sdk-api-key",
                )
            with Vertical(id="base-url-field"):
                yield Label("Base URL", id="provider-base-url-label")
                yield ShortcutInput(
                    placeholder="Provider base URL, e.g. http://localhost:11434",
                    id="provider-base-url",
                )
            yield Button("Load models", id="load-models-btn")
