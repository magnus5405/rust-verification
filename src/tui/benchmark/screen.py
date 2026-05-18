# mypy: disable-error-code="attr-defined,arg-type,misc,assignment,no-any-return"
"""Benchmark TUI split into widgets, services, and a session controller."""

from __future__ import annotations

import asyncio
import inspect
import time
from typing import Any
from pathlib import Path

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    ProgressBar,
    RadioButton,
    RadioSet,
    Select,
    Static,
    TextArea,
)
from textual.worker import WorkerCancelled

from src.models.config.log import log_to_file as _log
from src.models.model_interface import SDKSession
from src.models.model_manager import ModelManager
from src.models.model_capabilities import discover_model_capabilities_for_provider
from src.models.provider_profiles import copilot_provider_config_for_provider
from src.tui.models import ResolvedProviderConfig
from src.tui.config.services.config_loader import load_flat_runtime_config
from src.tui.settings import load_user_preferences, update_user_preferences
from src.tui.benchmark import actions
from src.tui.benchmark.services.benchmark_runner import run_benchmark, run_followup
from src.tui.benchmark.session_controller import BenchmarkSessionController
from src.tui.benchmark.state import BenchmarkUiState
from src.tui.benchmark.widgets.benchmark_name_input import BenchmarkNameInput
from src.tui.benchmark.widgets.followup_input import FollowupInput
from src.tui.benchmark.widgets.mode_selector import ModeSelector
from src.tui.benchmark.widgets.output_log import OutputLog
from src.tui.benchmark.widgets.predefined_task_select import PredefinedTaskSelect
from src.tui.benchmark.widgets.retry_count_input import RetryCountInput
from src.tui.benchmark.widgets.run_button import RunButton
from src.tui.benchmark.widgets.running_header import RunningHeader
from src.tui.benchmark.pipeline_progress_ui import pipeline_header_progress
from src.tui.benchmark.widgets.rust_input import build_rust_input
from src.tui.benchmark.widgets.turn_type_select import TurnTypeSelect
from src.tui.benchmark.widgets.verification_select import VerificationMethodSelect
from src.tui.common.boot_overlay import BootOverlay
from src.tui.common.navigation import close_or_return_home
from src.tui.common.status_bar import StatusBar
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.workspace import benchmark_name_validation_error
from src.utils.client_id import SDKClientKind

_BENCHMARK_BINDINGS = [
    Binding("ctrl+q", "quit", "Menu", priority=True),
    Binding("ctrl+n", "new_benchmark", "New benchmark"),
    Binding("ctrl+enter", "run_benchmark", "Run benchmark"),
    Binding("ctrl+enter", "stop_benchmark", "Stop benchmark"),
    Binding("ctrl+a", "select_all", "Select All", show=False),
]

_VERIFICATION_OPTIONS = [("Hax", "hax"), ("Aeneas", "aeneas")]
_AENEAS_ONLY_OPTIONS = [("Aeneas", "aeneas")]


def _configured_reasoning_effort(config: dict[str, object], sdk_id: str) -> str | None:
    """Return the selected SDK's reasoning effort when one is configured."""

    def _clean(value: object) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped:
                return stripped
        return None

    providers = config.get("providers")
    if isinstance(providers, dict):
        provider_config = providers.get(sdk_id)
        if isinstance(provider_config, dict):
            reasoning = _clean(provider_config.get("reasoning_effort"))
            if reasoning:
                return reasoning

    sdks = config.get("sdks")
    if isinstance(sdks, dict):
        sdk_config = sdks.get(sdk_id)
        if isinstance(sdk_config, dict):
            reasoning = _clean(sdk_config.get("reasoning_effort"))
            if reasoning:
                return reasoning

    for key in (f"{sdk_id}_reasoning_effort", "reasoning_effort"):
        reasoning = _clean(config.get(key))
        if reasoning:
            return reasoning
    return None


def _provider_config_from_flat(
    config: dict[str, object],
    provider_id: str,
) -> ResolvedProviderConfig:
    providers = config.get("providers")
    payload = providers.get(provider_id) if isinstance(providers, dict) else None
    provider_payload = payload if isinstance(payload, dict) else {}
    provider_type = str(provider_payload.get("type", provider_id) or provider_id)
    if provider_id == "default" and provider_type == "default":
        provider_type = "copilot"
    return ResolvedProviderConfig(
        provider_id=provider_id,
        type=provider_type,
        enabled=bool(provider_payload.get("enabled", False)),
        api_key=str(provider_payload.get("api_key", "") or ""),
        base_url=str(provider_payload.get("base_url", "") or ""),
        model=str(provider_payload.get("model", "") or ""),
        reasoning_effort=str(provider_payload.get("reasoning_effort", "") or ""),
        subagent_profile_id=(
            str(provider_payload.get("subagent_profile_id"))
            if provider_payload.get("subagent_profile_id")
            else None
        ),
        wire_api=str(provider_payload.get("wire_api", "") or ""),
        bearer_token=str(provider_payload.get("bearer_token", "") or ""),
        extra=(
            dict(provider_payload.get("extra", {}))
            if isinstance(provider_payload.get("extra"), dict)
            else {}
        ),
    )


def _format_context_token_count(value: int | None) -> str:
    if value is None:
        return "--"
    if value < 1_000:
        return f"{value:d}"

    suffix = "K"
    scaled = value / 1_000
    if value >= 1_000_000:
        suffix = "M"
        scaled = value / 1_000_000

    if scaled >= 100 or scaled.is_integer():
        text = f"{scaled:.0f}"
    elif scaled >= 10:
        text = f"{scaled:.1f}".rstrip("0").rstrip(".")
    else:
        text = f"{scaled:.2f}".rstrip("0").rstrip(".")
    return f"{text}{suffix}"


def _title_from_value(value: str | None, fallback: str = "--") -> str:
    if not value:
        return fallback
    return value.replace("_", " ").replace("-", " ").title()


class BenchmarkView:
    """Interactive TUI for running AI-driven benchmarks."""

    TITLE = "Benchmark Runner"
    BINDINGS = _BENCHMARK_BINDINGS

    CSS = """
    #mode-row {
        width: 1fr;
        height: auto;
        padding: 1 0 0 2;
        align: left middle;
        grid-gutter: 1;
    }
    #mode-selector {
        width: 5fr;
        height: auto;
    }
    #turn-type-select {
        padding-right: 1;
    }
    #config-row {
        width: 1fr;
        height: 6;
        padding: 0 2 0 0;
        layout: grid;
        grid-size: 2;
        grid-columns: 1fr 10;
        grid-gutter: 1;
        align: left middle;
    }
    #config-row.benchmark-active {
        grid-columns: 1fr 18;
    }
    #idle-panel {
        width: 1fr;
        height: 6;
        margin: 0;
        padding-top: 0;
        padding-left: 2;
        align: left middle;
    }
    #bench-name {
        width: 1fr;
        min-width: 14;
    }
    #mode-radio {
        height: auto;
        width: 1fr;
        min-width: 28;
        layout: horizontal;
        padding: 0;
    }
    #predefined-select {
        width: 1fr;
        min-width: 24;
        margin-left: 1;
        margin-right: 0;
        display: none;
    }
    #verification-method-select {
        width: 14;
        min-width: 12;
        max-width: 14;
        margin-left: 1;
    }
    #turn-type-select {
        width: 1fr;
        min-width: 14;
        margin-left: 1;
    }
    #retry-count {
        width: 8;
        min-width: 8;
        max-width: 8;
        margin-left: 1;
    }
    #input-area {
        height: 10;
        margin: 0 2;
        padding-left: 1;
        padding-right: 1;
    }
    #run-control {
        height: 6;
        padding-right: 0;
        width: 10;
        min-width: 10;
        max-width: 10;
        align: right middle;
    }
    #run-control.benchmark-active {
        width: 18;
        min-width: 18;
        max-width: 18;
    }
    #run-btn {
        margin-right: 2;
        width: 10;
        min-width: 10;
    }
    #running-panel {
        width: 1fr;
        min-width: 66;
        height: 6;
        margin-top: 0;
        margin-bottom: 1;
        padding: 1 0 1 0;
        align: left middle;
        layout: grid;
        grid-size: 5;
        grid-columns: 2fr 22 1fr 22 1fr;
        grid-gutter: 1;
        display: none;
    }
    #running-title,
    #mode-progress,
    #progress-meta,
    #context-usage,
    #running-spacer {
        margin-top: 1;
    }
    #run-meta, {
        margin-right: 2;
        margin-top: 1;
    }
    #mode-progress {
        width: 20;
        min-width: 14;
        max-width: 20;
        height: 1;
        margin-top: 1;
    }
    #running-title {
        width: 1fr;
        min-width: 0;
        padding-left: 2;
        text-style: bold;
        content-align: left middle;
        text-align: left;
    }
    #progress-meta {
        padding-left: 0;
        width: 1fr;
        min-width: 24;
        color: $text;
        content-align: left middle;
        text-align: left;
    }
    #context-usage {
        width: 22;
        min-width: 22;
        max-width: 22;
        height: 1;
        color: $text-muted;
        content-align: center middle;
        text-align: center;
        display: none;
    }
    #run-meta {
        width: auto;
        min-width: 5;
        color: $text;
        content-align: right middle;
        text-align: right;
        padding-right: 1;
        display: none;
    }
    #running-spacer {
        width: 1fr;
    }
    #output-container {
        height: 1fr;
        padding: 0 2 0 2;
        margin-bottom: 0;
    }
    #followup-row {
        width: 1fr;
        height: auto;
        padding: 1 2 1 2;
        align: left middle;
        display: none;
    }
    #followup-input {
        width: 1fr;
    }
    #followup-send-btn {
        min-width: 10;
        margin-left: 1;
    }
    .user-msg {
        margin: 1 0 0 0;
    }
    .assistant-msg {
        margin: 0 0 0 0;
    }
    .tool-msg {
        margin: 0 0 0 2;
        color: $warning;
    }
    .tool-result-msg {
        margin: 0 0 0 4;
        color: $text;
    }
    .reasoning-msg {
        margin: 0 0 0 2;
        color: $text-muted;
    }
    .error-msg {
        margin: 0 0 0 0;
        color: $error;
    }
    .session-msg {
        margin: 0 0 0 0;
        color: $accent;
    }
    .meta-msg {
        margin: 0 0 0 0;
        color: $text-muted;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.state = BenchmarkUiState()
        self._modelManager: ModelManager
        self._predefined_loader = PredefinedTaskLoader()
        self._session: SDKSession | None = None
        self._container: Any | None = None
        self._pipeline: Any | None = None
        self._benchmark_controller: Any | None = None
        self._benchmark_view: Any | None = None
        self._t0 = 0.0
        self.session_controller = BenchmarkSessionController(self)

    @property
    def _busy(self) -> bool:
        return self.state.busy

    @_busy.setter
    def _busy(self, value: bool) -> None:
        self.state.busy = value

    @property
    def _active_workspace(self) -> Path | None:
        return self.state.active_workspace

    @_active_workspace.setter
    def _active_workspace(self, value: Path | None) -> None:
        self.state.active_workspace = value

    def compose(self) -> ComposeResult:
        yield Header()
        yield StatusBar("Starting…")
        with Horizontal(id="mode-row"):
            yield ModeSelector(id="mode-selector")
            yield TurnTypeSelect()
        with Horizontal(id="config-row"):
            with Horizontal(id="idle-panel"):
                yield BenchmarkNameInput()
                yield PredefinedTaskSelect()
                yield VerificationMethodSelect()
                yield RetryCountInput()
            with RunningHeader(id="running-panel"):
                pass
            with Horizontal(id="run-control"):
                yield Static("00:00", id="run-meta")
                yield RunButton()
        yield build_rust_input()
        with OutputLog():
            yield Static(
                "[dim]Configure a benchmark name, select mode, and press Run.[/dim]",
                id="welcome-msg",
            )
        with FollowupInput(id="followup-row"):
            pass
        yield Footer()
        yield BootOverlay("Initializing models...")

    async def on_mount(self) -> None:
        self._boot()

    def _status(self) -> StatusBar:
        return self.query_one("#status-bar", StatusBar)

    def _selected_task_status_text(self) -> str:
        if self.state.input_mode == "predefined_task":
            try:
                selected = self.query_one("#predefined-select", Select).value
            except Exception:
                selected = None
            return selected if isinstance(selected, str) and selected else "--"

        labels = {
            "rust_code": "Custom Rust Code",
            "natural_language": "Custom Natural Language",
            "cargo_crate": "Custom Cargo Crate",
        }
        return labels.get(self.state.input_mode, _title_from_value(self.state.input_mode))

    def _format_status_message(self) -> str:
        parts = [
            f"[b]Profile:[/b] {escape(self.state.provider_id)}",
            f"[b]Model:[/b] {escape(self.state.model_id or 'default')}",
            (
                "[b]Verification:[/b] "
                f"{escape(_title_from_value(self.state.selected_verification_method))}"
            ),
            f"[b]Task:[/b] {escape(self._selected_task_status_text())}",
            (
                "[b]Turn Type:[/b] "
                f"{escape(_title_from_value(self.state.selected_turn_type))}"
            ),
        ]
        if self.state.reasoning:
            parts.append(f"[b]reasoning={escape(self.state.reasoning)}[/b]")
        return ", ".join(parts)

    def _update_status_bar(self) -> None:
        if self.state.config_error:
            return
        self._status().update(self._format_status_message())

    def _hide_boot_overlay(self) -> None:
        self.query_one("#boot-overlay", BootOverlay).hide()

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        status = self._status()
        try:
            self.state.config_error = None
            self._modelManager = ModelManager(self.session_controller.bench_log)
            config = load_flat_runtime_config()
            preferences = load_user_preferences()
            available_clients = self._modelManager.get_available_clients()
            saved_provider = config.get("selected_provider") or config.get("selected_sdk")
            self.state.provider_id = (
                saved_provider if isinstance(saved_provider, str) and saved_provider else "default"
            )
            if "copilot" in available_clients:
                self.state.sdk_id = "copilot"
            elif available_clients:
                self.state.sdk_id = available_clients[0]
            else:
                raise RuntimeError("No SDK backends are available.")

            provider = _provider_config_from_flat(config, self.state.provider_id)
            self.state.provider_config = copilot_provider_config_for_provider(provider)
            model_key = f"{self.state.provider_id}_model"
            saved_model = provider.model or config.get(model_key) or config.get("copilot_model")
            if not saved_model:
                raise RuntimeError(f"No saved model for {self.state.provider_id}.")
            self.state.model_id = str(saved_model)
            self.state.model_capabilities = discover_model_capabilities_for_provider(
                provider,
                self.state.model_id,
            )

            self.state.saved_sdk_option = SDKClientKind.COPILOT_CLIENT

            self.state.reasoning = _configured_reasoning_effort(config, self.state.provider_id)

            verification_select = self.query_one("#verification-method-select", Select)
            verification_select.set_options(_VERIFICATION_OPTIONS)
            verification_select.disabled = False
            saved_verification = config.get("verification_method")
            valid = {value for _, value in _VERIFICATION_OPTIONS}
            self.state.selected_verification_method = (
                saved_verification
                if isinstance(saved_verification, str) and saved_verification in valid
                else "aeneas"
            )
            verification_select.value = self.state.selected_verification_method

            turn_type_select = self.query_one("#turn-type-select", Select)
            saved_turn_type = getattr(preferences, "turn_type", "continuous")
            self.state.selected_turn_type = (
                saved_turn_type
                if isinstance(saved_turn_type, str)
                and saved_turn_type in {"continuous", "sequential"}
                else "continuous"
            )
            turn_type_select.value = self.state.selected_turn_type

            retry_input = self.query_one("#retry-count", Input)
            self.state.max_retries = preferences.max_retries
            retry_input.value = str(self.state.max_retries)

            self._apply_saved_benchmark_preferences(preferences)

            predefined_select = self.query_one("#predefined-select", Select)
            tasks = self._predefined_loader.list_tasks()
            predefined_select.set_options(
                [(f"{task.name} — {task.task_id}", task.task_id) for task in tasks]
            )
            if preferences.predefined_task_id:
                predefined_ids = {task.task_id for task in tasks}
                if preferences.predefined_task_id in predefined_ids:
                    predefined_select.value = preferences.predefined_task_id
            self._update_status_bar()
            self._update_run_button_state()
        except Exception as exc:
            self.state.config_error = str(exc)
            self.state.model_id = ""
            status.update(f"[red]Configuration error:[/red] {escape(str(exc))}")
            self.notify(f"Benchmark configuration error: {exc}", severity="error")
            self._update_run_button_state()
        finally:
            self._hide_boot_overlay()

    def _apply_saved_benchmark_preferences(self, preferences: Any) -> None:
        mode = getattr(preferences, "benchmark_type", "")
        if not isinstance(mode, str) or not mode:
            return
        button_id = {
            "rust_code": "rb-rust",
            "natural_language": "rb-nl",
            "cargo_crate": "rb-crate",
            "predefined_task": "rb-predefined",
        }.get(mode)
        if not button_id:
            return
        radio_button = self.query_one(f"#{button_id}", RadioButton)
        radio_button.value = True
        actions.apply_input_mode(self, button_id)

    def _task_selector_options(self) -> tuple[str, list[tuple[str, str]]]:
        tasks = self._predefined_loader.list_tasks()
        if self.state.input_mode == "cargo_crate":
            tasks = [task for task in tasks if task.input_type == "cargo_crate"]
            return (
                "Select crate example...",
                [(f"{task.name} — {task.task_id}", task.task_id) for task in tasks],
            )
        if self.state.input_mode == "predefined_task":
            return (
                "Select predefined task...",
                [(f"{task.name} — {task.task_id}", task.task_id) for task in tasks],
            )
        return "Select task...", []

    def _refresh_predefined_select(self, preferred_task_id: str = "") -> None:
        predefined_select = self.query_one("#predefined-select", Select)
        current_value = predefined_select.value
        prompt, options = self._task_selector_options()
        predefined_select.prompt = prompt
        predefined_select.set_options(options)
        option_ids = {value for _, value in options}
        selected_task_id = (
            preferred_task_id
            if preferred_task_id
            else current_value if isinstance(current_value, str) else ""
        )
        if selected_task_id in option_ids:
            predefined_select.value = selected_task_id

    def _refresh_verification_select(self) -> None:
        verification_select = self.query_one("#verification-method-select", Select)
        if self.state.input_mode == "cargo_crate":
            verification_select.set_options(_AENEAS_ONLY_OPTIONS)
            self.state.selected_verification_method = "aeneas"
            verification_select.value = "aeneas"
            verification_select.disabled = True
            update_user_preferences(
                selected_provider=self.state.provider_id,
                verification_method="aeneas",
            )
            return

        verification_select.set_options(_VERIFICATION_OPTIONS)
        if self.state.selected_verification_method not in {"hax", "aeneas"}:
            self.state.selected_verification_method = "aeneas"
        verification_select.value = self.state.selected_verification_method
        verification_select.disabled = False

    def _get_benchmark_name(self) -> str:
        return self.query_one("#bench-name", Input).value.strip()

    def _get_max_retries(self, *, notify: bool = True) -> int | None:
        raw_value = self.query_one("#retry-count", Input).value.strip()
        if not raw_value:
            if notify:
                self.notify("Enter a retry count.", severity="warning")
            return None
        try:
            max_retries = int(raw_value)
        except ValueError:
            if notify:
                self.notify("Retry count must be a whole number.", severity="warning")
            return None
        if max_retries < 0:
            if notify:
                self.notify("Retry count cannot be negative.", severity="warning")
            return None
        return max_retries

    def _update_running_elapsed(self) -> None:
        if self.state.running_started_at is None or not self.state.benchmark_active:
            return
        elapsed = int(time.monotonic() - self.state.running_started_at)
        minutes, seconds = divmod(elapsed, 60)
        hours, minutes = divmod(minutes, 60)
        elapsed_text = (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
        )
        self.query_one("#run-meta", Static).update(elapsed_text)

    def _context_usage_text(self) -> str:
        used = _format_context_token_count(self.state.session_context_current_tokens)
        limit = _format_context_token_count(self.state.session_context_token_limit)
        return f"Context: {used}/{limit}"

    def _progress_stage_text(self) -> str:
        pipeline = getattr(self, "_pipeline", None)
        if pipeline is not None:
            percent, stage_cur, stage_den, _ = pipeline_header_progress(pipeline)
            if stage_den <= 0:
                return "0% ⋅ Stage 0/0"
            return f"{percent:d}% ⋅ Stage {stage_cur}/{stage_den}"
        total = max(0, self.state.progress_total_steps)
        completed = max(0, min(self.state.progress_completed_steps, total))
        percent = round((completed / total) * 100) if total else 0
        return f"{percent:d}% ⋅ Stage {completed}/{total}"

    def _update_progress_meta_label(self) -> None:
        self.query_one("#progress-meta", Static).update(self._progress_stage_text())

    def _update_context_usage_label(self) -> None:
        self.query_one("#context-usage", Static).update(self._context_usage_text())

    def _reset_context_usage(self) -> None:
        self.state.session_context_token_limit = None
        self.state.session_context_current_tokens = None
        self.state.session_context_messages_length = None
        self._update_context_usage_label()

    def _set_benchmark_active(self, active: bool, *, benchmark_name: str = "") -> None:
        self.state.benchmark_active = active
        if benchmark_name:
            self.state.active_benchmark_name = benchmark_name
        elif not active:
            self.state.active_benchmark_name = ""
        if active:
            if self.state.running_started_at is None:
                self.state.running_started_at = time.monotonic()
            if self.state.running_timer:
                self.state.running_timer.stop()
            self.state.running_timer = self.set_interval(1.0, self._update_running_elapsed)
        else:
            if self.state.running_timer:
                self.state.running_timer.stop()
                self.state.running_timer = None
            self.state.running_started_at = None
        self._update_run_button_state()
        self.refresh_bindings()

    def _update_run_button_state(self) -> None:
        config_row = self.query_one("#config-row", Horizontal)
        mode_row = self.query_one("#mode-row", Horizontal)
        idle_panel = self.query_one("#idle-panel", Horizontal)
        running_panel = self.query_one("#running-panel", Horizontal)
        run_control = self.query_one("#run-control", Horizontal)
        run_button = self.query_one("#run-btn", RunButton)
        run_meta = self.query_one("#run-meta", Static)
        running_title = self.query_one("#running-title", Static)
        welcome = self.query_one("#welcome-msg", Static)
        progress = self.query_one("#mode-progress", ProgressBar)
        progress_meta = self.query_one("#progress-meta", Static)
        context_usage = self.query_one("#context-usage", Static)
        bench_name = self.query_one("#bench-name", Input)
        retry_input = self.query_one("#retry-count", Input)
        turn_type_select = self.query_one("#turn-type-select", Select)
        mode_radio = self.query_one("#mode-radio", RadioSet)
        predefined_select = self.query_one("#predefined-select", Select)
        text_area = self.query_one("#input-area", TextArea)
        followup_row = self.query_one("#followup-row", Horizontal)
        followup_input = self.query_one("#followup-input", Input)
        followup_send = self.query_one("#followup-send-btn")

        show_setup = not self.state.benchmark_active
        show_predefined = show_setup and self.state.input_mode in {
            "cargo_crate",
            "predefined_task",
        }
        show_followup = self.state.benchmark_active
        enable_followup = (
            show_followup and not self.state.busy and self._has_active_benchmark_session()
        )

        mode_row.display = show_setup
        config_row.set_class(self.state.benchmark_active, "benchmark-active")
        idle_panel.display = show_setup
        running_panel.display = self.state.benchmark_active
        run_control.set_class(self.state.benchmark_active, "benchmark-active")
        welcome.display = show_setup

        bench_name.disabled = not show_setup
        bench_name.display = show_setup
        if show_predefined:
            bench_name.styles.width = "40%"
            bench_name.styles.max_width = "40%"
        else:
            bench_name.styles.width = "1fr"
            bench_name.styles.max_width = None
        retry_input.disabled = not show_setup
        retry_input.display = show_setup
        turn_type_select.disabled = not show_setup
        turn_type_select.display = show_setup
        mode_radio.disabled = not show_setup
        mode_radio.display = show_setup

        predefined_select.display = show_predefined
        predefined_select.disabled = not show_predefined

        hide_text_area = self.state.input_mode == "predefined_task"
        text_area.display = show_setup and not hide_text_area
        text_area.disabled = not show_setup or hide_text_area

        followup_row.display = show_followup
        followup_input.disabled = not enable_followup
        followup_send.disabled = not enable_followup

        if self.state.benchmark_active:
            run_button.label = "■ End"
            run_button.variant = "error"
            run_button.tooltip = "Stop benchmark"
            run_button.disabled = False
            run_meta.display = True
            running_title.update(self.state.active_benchmark_name or "Benchmark")
            progress.display = True
            progress_meta.display = True
            self._update_progress_meta_label()
            context_usage.display = True
            self._update_context_usage_label()
            if self.state.running_started_at is None:
                run_meta.update("00:00")
        else:
            run_button.label = "▶ Run"
            run_button.variant = "success"
            run_button.tooltip = "Start benchmark"
            run_button.disabled = (
                self.state.busy or bool(self.state.config_error) or not self.state.model_id
            )
            running_title.update("")
            run_meta.display = False
            run_meta.update("00:00")
            progress_meta.display = False
            progress_meta.update("0% ⋅ Stage 0/0")
            context_usage.display = False
            context_usage.update("Context: --/--")
            progress.display = False
            progress.update(total=100, progress=0)

    def _has_active_benchmark_session(self) -> bool:
        view = getattr(self, "_benchmark_view", None)
        return (
            (view is not None and view.is_benchmark_active())
            or self._modelManager.get_active_session() is not None
            or getattr(self, "_session", None) is not None
        )

    def _reset_output_container(self) -> None:
        container = self.query_one("#output-container")
        to_remove = [child for child in container.children if child.id != "welcome-msg"]
        if not to_remove:
            return

        async def _do_reset() -> None:
            await container.remove_children(to_remove)
            container.scroll_home(animate=False)
            reset = getattr(container, "reset_scroll_state", None)
            if callable(reset):
                reset()

        self.call_next(_do_reset)

    def _finalize_benchmark_end(
        self, *, clear_output: bool = True, write_manual_end: bool = True
    ) -> None:
        active_workspace = self._modelManager.getActiveWorkspace()
        if active_workspace is not None and write_manual_end:
            try:
                with (active_workspace / "benchmark.log").open("a", encoding="utf-8") as handle:
                    handle.write("\n=== Benchmark ended manually ===\n")
            except Exception:
                pass
        self.state.busy = False
        self.state.manual_end_requested = False
        self.state.active_workspace = None
        self.state.benchmark_metrics_collector = None
        self.state.benchmark_pipeline_state = None
        self._session = None
        self._benchmark_view = None
        self._benchmark_controller = None
        self.state.progress_total_steps = 0
        self.state.progress_completed_steps = 0
        self.state.benchmark_turns_completed = 0
        self._reset_context_usage()
        self._update_progress_meta_label()
        self.query_one("#mode-progress", ProgressBar).update(total=100, progress=0)
        self._set_benchmark_active(False)
        self.query_one("#bench-name", Input).value = ""
        self.query_one("#input-area", TextArea).clear()
        self.query_one("#followup-input", Input).value = ""
        if clear_output:
            self._reset_output_container()

    async def _abort_local_session(self) -> None:
        session = getattr(self, "_session", None)
        if session is None:
            return

        for method_name in ("abort", "stop", "close"):
            method = getattr(session, method_name, None)
            if method is None:
                continue
            result = method()
            if inspect.isawaitable(result):
                await result
            return

    @work(exclusive=True, group="benchmark-stop")
    async def _stop_active_benchmark_session(self, *, finalize_when_done: bool = False) -> None:
        try:
            view = getattr(self, "_benchmark_view", None)
            if view is not None and view.is_benchmark_active():
                view.end_benchmark()
            elif self._modelManager.get_active_session() is not None:
                await self._modelManager.stop_session()
            else:
                await self._abort_local_session()
        except Exception as exc:
            _log({"event": "benchmark_stop_session_error", "error": str(exc)}, source="benchmark")
        finally:
            self._session = None
            if finalize_when_done:
                self._finalize_benchmark_end()

    def _request_benchmark_end(self) -> None:
        if not self.state.benchmark_active:
            return
        self.state.manual_end_requested = True
        self.query_one("#followup-input", Input).value = ""
        if self.state.busy:
            self._stop_active_benchmark_session()
            self.notify("Ending benchmark...", severity="warning")
            self.workers.cancel_group(self, "benchmark")
            return
        self._stop_active_benchmark_session(finalize_when_done=True)

    def _request_followup_send(self) -> None:
        if self.state.busy:
            self.notify("Wait for the current agent turn to finish.", severity="warning")
            return
        if not self.state.benchmark_active or not self._has_active_benchmark_session():
            self.notify("Start a benchmark before sending a follow-up.", severity="warning")
            return
        prompt = " ".join(self.query_one("#followup-input", Input).value.splitlines()).strip()
        if not prompt:
            self.notify("Enter a follow-up message.", severity="warning")
            return
        self._send_followup(prompt)

    def _request_benchmark_start(self) -> None:
        if self.state.busy:
            self.notify("A benchmark is still running.", severity="warning")
            return
        if self.state.benchmark_active:
            self.notify(
                "End the current benchmark before starting another one.", severity="warning"
            )
            return
        if self.state.config_error:
            self.notify(self.state.config_error, severity="error")
            self._update_run_button_state()
            return
        if not self.state.model_id:
            self.notify(
                "Configure and save a model profile before running a benchmark.",
                severity="error",
            )
            self._update_run_button_state()
            return

        name = self._get_benchmark_name()
        if not name:
            self.notify("Enter a benchmark name.", severity="warning")
            self._update_run_button_state()
            return
        name_error = benchmark_name_validation_error(name)
        if name_error:
            self.notify(name_error, severity="error")
            self._update_run_button_state()
            return

        max_retries = self._get_max_retries()
        if max_retries is None:
            self._update_run_button_state()
            return
        self.state.max_retries = max_retries
        self.query_one("#retry-count", Input).value = str(max_retries)
        update_user_preferences(max_retries=max_retries)

        existing = self._modelManager._workspace_mgr.base_dir / name
        if existing.exists():
            self.notify(
                f"Benchmark '{name}' already exists under benchmarks/. Choose a different name.",
                severity="error",
            )
            self._update_run_button_state()
            return

        self._start_benchmark()

    @work(exclusive=True, group="benchmark")
    async def _start_benchmark(self) -> None:
        name = self.query_one("#bench-name", Input).value.strip()
        container = self.query_one("#output-container")
        predefined_task_id: str | None = None
        text = ""
        if self.state.input_mode == "predefined_task":
            selected = self.query_one("#predefined-select", Select).value
            if not isinstance(selected, str):
                self.notify("Select a predefined task.", severity="warning")
                return
            predefined_task_id = selected
        elif self.state.input_mode == "cargo_crate":
            text = self.query_one("#input-area", TextArea).text.strip()
            selected = self.query_one("#predefined-select", Select).value
            if text:
                predefined_task_id = None
            elif isinstance(selected, str):
                predefined_task_id = selected
            else:
                self.notify(
                    "Select a crate example or enter a crate directory path.",
                    severity="warning",
                )
                return
        else:
            text = self.query_one("#input-area", TextArea).text.strip()
            if not text:
                self.notify("Enter Rust code or a description.", severity="warning")
                return

        self.state.busy = True
        self.state.manual_end_requested = False
        self.state.active_workspace = None
        self.state.benchmark_metrics_collector = None
        self.state.benchmark_pipeline_state = None
        self.state.run_input_tokens_total = 0
        self.state.run_output_tokens_total = 0
        self.state.progress_total_steps = 0
        self.state.progress_completed_steps = 0
        self.state.session_context_token_limit = None
        self.state.session_context_current_tokens = None
        self.state.session_context_messages_length = None
        self.state.last_turn_session_error = None
        self.state.benchmark_turns_completed = 0
        self.state.live_output_widget = None
        self.state.live_output_lines = []
        self.state.live_output_title = ""
        self._set_benchmark_active(True, benchmark_name=name)

        try:
            await run_benchmark(
                self,
                name=name,
                container=container,
                text=text,
                predefined_task_id=predefined_task_id,
            )
        except (WorkerCancelled, asyncio.CancelledError):
            if self.state.manual_end_requested:
                self.session_controller.mount_output(
                    "[bold yellow]Benchmark ended by user.[/bold yellow]", "session-msg"
                )
            raise
        except Exception as exc:
            self.state.last_turn_session_error = str(exc)
            await container.mount(
                Static(
                    f"[red]Benchmark failed to start: {escape(str(exc))}[/red]",
                    classes="assistant-msg",
                )
            )
            self.notify(f"Benchmark failed to start: {exc}", severity="error")
        finally:
            if self.state.bench_log_file and not self.state.bench_log_file.closed:
                self.state.bench_log_file.close()
            self.state.bench_log_file = None
            self.state.busy = False
            has_active_session = self._has_active_benchmark_session()
            startup_failed = (
                not self.state.manual_end_requested
                and not has_active_session
                and self.state.last_turn_session_error is not None
            )
            if self.state.manual_end_requested or not has_active_session:
                self._finalize_benchmark_end(
                    clear_output=not startup_failed,
                    write_manual_end=self.state.manual_end_requested,
                )
            else:
                self._update_run_button_state()

    @work(exclusive=True, group="benchmark")
    async def _send_followup(self, prompt: str) -> None:
        container = self.query_one("#output-container")
        if not self.state.benchmark_active:
            self.notify("No active benchmark session to continue.", severity="warning")
            return
        self.state.busy = True
        self.state.manual_end_requested = False
        self._update_run_button_state()
        self.query_one("#followup-input", Input).value = ""

        try:
            await run_followup(self, prompt=prompt, container=container)
        except (WorkerCancelled, asyncio.CancelledError):
            if self.state.manual_end_requested:
                self.session_controller.mount_output(
                    "[bold yellow]Benchmark ended by user.[/bold yellow]", "session-msg"
                )
            raise
        finally:
            self.state.busy = False
            if self.state.manual_end_requested:
                self._finalize_benchmark_end()
            else:
                self._update_run_button_state()

    async def _run_session_turn(self, prompt: str, container: Any) -> None:
        await self.session_controller.run_session_turn(prompt, container)

    def on_select_changed(self, event: Select.Changed) -> None:
        if not event.select.has_focus:
            return
        if event.select.id == "verification-method-select":
            value = event.value
            if isinstance(value, str) and value != self.state.selected_verification_method:
                self.state.selected_verification_method = value
                update_user_preferences(
                    selected_provider=self.state.provider_id,
                    verification_method=value,
                )
                self._update_status_bar()
        if event.select.id == "turn-type-select":
            value = event.value
            if isinstance(value, str) and value != self.state.selected_turn_type:
                self.state.selected_turn_type = value
                update_user_preferences(turn_type=value)
                self._update_status_bar()
        if event.select.id == "predefined-select":
            if isinstance(event.value, str):
                benchmark_type = (
                    "cargo_crate"
                    if self.state.input_mode == "cargo_crate"
                    else "predefined_task"
                )
                update_user_preferences(
                    benchmark_type=benchmark_type,
                    predefined_task_id=event.value,
                )
                self._update_status_bar()

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        actions.apply_input_mode(self, event.pressed.id or "")
        self._refresh_verification_select()
        self._refresh_predefined_select()
        update_user_preferences(benchmark_type=self.state.input_mode)
        self._update_status_bar()
        self._update_run_button_state()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run-btn":
            if self.state.benchmark_active:
                self._request_benchmark_end()
            else:
                self._request_benchmark_start()
        if event.button.id == "followup-send-btn":
            self._request_followup_send()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "bench-name":
            self._update_run_button_state()
        if event.input.id == "retry-count":
            max_retries = self._get_max_retries(notify=False)
            if max_retries is not None:
                self.state.max_retries = max_retries

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "followup-input":
            self._request_followup_send()

    def action_select_all(self) -> None:
        text_area = self.query_one("#input-area", TextArea)
        if not text_area.disabled and text_area.has_focus:
            text_area.select_all()

    def action_run_benchmark(self) -> None:
        if self.state.benchmark_active:
            self._request_benchmark_end()
        else:
            self._request_benchmark_start()

    def action_stop_benchmark(self) -> None:
        self._request_benchmark_end()

    def action_new_benchmark(self) -> None:
        if self.state.benchmark_active:
            self.notify(
                "End the current benchmark before starting another one.", severity="warning"
            )
            return
        if self.state.busy:
            self.notify("A benchmark is still running.", severity="warning")
            return
        self.query_one("#bench-name", Input).value = ""
        self.query_one("#input-area", TextArea).clear()
        self.query_one("#followup-input", Input).value = ""
        self._update_run_button_state()

    async def action_quit(self) -> None:
        _log({"event": "benchmark_tui_quit"}, source="benchmark")
        if self.state.benchmark_active:
            self.state.manual_end_requested = True
            self.query_one("#followup-input", Input).value = ""
            self.workers.cancel_group(self, "benchmark")
        if (
            getattr(self, "_modelManager", None) is not None
            and self._modelManager.get_active_session() is not None
        ):
            try:
                await self._modelManager.stop_session()
            except Exception:
                pass
        await close_or_return_home(self)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "run_benchmark":
            return not self.state.benchmark_active
        if action == "stop_benchmark":
            return self.state.benchmark_active
        return True


class BenchmarkScreen(BenchmarkView, Screen[None]):
    """Launcher-hosted benchmark TUI screen."""

    CSS = BenchmarkView.CSS
    BINDINGS = _BENCHMARK_BINDINGS


class BenchmarkApp(BenchmarkView, App[None]):
    """Standalone benchmark TUI app."""

    CSS = BenchmarkView.CSS
    BINDINGS = _BENCHMARK_BINDINGS
