"""Benchmark TUI — interactive Textual app for running benchmarks.

Supports four input modes:
  1. **Rust Code** — user pastes Rust code, AI builds/tests/verifies it.
  2. **Natural Language** — user describes the problem, AI generates + verifies.
  3. **Verina Benchmark** — user picks a pre-existing Lean 4 benchmark.
  4. **Predefined Task** — user picks a task from the repo ``tasks/`` tree (single run).

The AI drives the pipeline via custom Copilot SDK tools (cargo build, cargo
test, cargo hax into lean, lake build, read/write file) and reacts to errors.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Awaitable, Callable

from textual.timer import Timer
from textual.worker import WorkerCancelled

import yaml
from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    LoadingIndicator,
    ProgressBar,
    RadioButton,
    RadioSet,
    Select,
    Static,
    TextArea,
)
from textual import work

# Ensure local package imports work when this file is executed directly
# (e.g., `python src/benchmarks/tui.py`) instead of via `-m`.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from copilot import PermissionHandler
from copilot.generated.session_events import SessionEventType

from src.agent import CopilotClient
from src.agent.log import log_to_file as _log

from src.benchmark.benchmark import (
    BenchmarkMetricsCollector,
    build_metrics_payload,
    collect_llvm_cov_metrics,
)
from src.benchmark.benchmark_session import (
    BenchmarkSessionBridge,
    BenchmarkStreamHandler,
    custom_agents_config,
)
from src.models.tools import create_benchmark_tools
from src.benchmark.loader.predefined import (
    PredefinedTaskLoader,
    pipeline_mode_for_predefined,
)
from src.benchmark.loader.verina import VerinaLoader
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.instructions.prompt import (
    BENCHMARK_PIPELINE_STEPS as _PIPELINE_STEPS,
    NATURAL_LANGUAGE_PROMPT as _NATURAL_LANGUAGE_PROMPT,
    RUST_CODE_PROMPT as _RUST_CODE_PROMPT,
    VERINA_PROMPT as _VERINA_PROMPT,
)

# Copilot model config written by the config TUI.
_COPILOT_CFG_PATH = Path(__file__).resolve().parent.parent / "copilot" / "config.yaml"


def _load_copilot_config() -> dict:
    if _COPILOT_CFG_PATH.exists():
        with open(_COPILOT_CFG_PATH) as f:
            return yaml.safe_load(f) or {}
    return {}


class TextualBenchmarkBridge(BenchmarkSessionBridge):
    """Connect :class:`BenchmarkStreamHandler` to Textual widgets."""

    def __init__(self, app: "BenchmarkApp") -> None:
        self._app = app

    def schedule_coro(self, coro: Awaitable[Any]) -> None:
        def _go() -> None:
            asyncio.create_task(coro)

        self._app.call_later(_go)

    def emit_user_visible(self, rich_markup: str, css_class: str) -> None:
        self._app._mount_widget(Static(rich_markup, classes=css_class))

    def set_pipeline_step(self, step_index: int) -> None:
        self._app._set_step(step_index)

    def scroll_output(self) -> None:
        self._app._scroll_output()

    def get_output_container(self) -> Any:
        return self._app._container

    def mount_widget_async(self, widget: Any) -> None:
        container = self._app._container

        async def _m() -> None:
            if container is not None and container.is_attached:
                await container.mount(widget)
                container.scroll_end(animate=False)

        self.schedule_coro(_m())

    def update_streaming_widget(self, widget: Any, full_markup: str) -> None:
        widget.update(full_markup)


# ---------------------------------------------------------------------------
# TUI App
# ---------------------------------------------------------------------------


class BenchmarkApp(App):
    """Interactive TUI for running AI-driven benchmarks."""

    TITLE = "Benchmark Runner"
    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit"),
        Binding("ctrl+n", "new_benchmark", "New benchmark"),
        Binding("ctrl+enter", "run_benchmark", "Run benchmark"),
        Binding("ctrl+a", "select_all", "Select All", show=False),
    ]

    CSS = """
    #status-bar {
        width: 1fr;
        height: auto;
        padding: 0 1;
        background: $surface;
    }
    #config-row {
        width: 1fr;
        height: 5;
        padding: 1;
        padding-bottom: 0;
        layout: grid;
        grid-size: 2;
        grid-columns: 1fr auto;
        grid-gutter: 1;
        align: left middle;
    }
    #idle-panel {
        width: 1fr;
        height: 5;
        align: left middle;
    }
    #bench-name {
        width: 20;
    }
    #mode-radio {
        height: auto;
        width: 1fr;
        min-width: 28;
        layout: horizontal;
        padding: 0 1;
    }
    #mode-progress {
        height: 1;
        width: auto;
        min-width: 20;
        margin: 0;
        display: none;
    }
    #verina-select {
        width: 24;
        margin: 0 1;
        display: none;
    }
    #verina-select.show, #predefined-select.show {
        display: block;
    }
    #predefined-select {
        width: 24;
        margin: 0 1;
        display: none;
    }
    #input-area {
        height: 10;
        margin: 0 2;
        padding-left: 1;
        padding-right: 1;
        padding-bottom: 1;
    }
    #input-area.hidden {
        display: none;
        height: 0;
        margin: 0;
    }
    #input-area.collapsed {
        height: 0;
        margin: 0;
        display: none;
    }
    #run-btn {
        min-width: 12;
        margin-left: 2;
        margin-right: 1;
    }
    #run-control {
        height: 5;
        width: auto;
        align: center middle;
    }
    #running-panel {
        width: 1fr;
        min-width: 20;
        height: 5;
        padding: 0 1;
        align: center middle;
        layout: grid;
        grid-size: 3;
        grid-columns: auto 1fr auto;
        grid-gutter: 1;
        display: none;
    }
    #running-title {
        min-width: 18;
        width: 24;
        text-style: bold;
        content-align: center middle;
        text-align: center;
    }
    #title-wrap {
        width: 1fr;
        min-width: 10;
        align: center middle;
    }
    #progress-wrap {
        width: 1fr;
        min-width: 20;
        align: center middle;
    }
    #run-meta {
        color: $text-muted;
        width: 8;
        height: 5;
        content-align: center middle;
        text-align: center;
    }
    #output-container {
        height: 1fr;
        padding: 2;
        padding-top: 0;
        padding-bottom: 0;
        margin-top: 0;
        margin-bottom: 1;
    }
    #followup-row {
        width: 1fr;
        height: 4;
        padding: 0 2 1 2;
        align: center middle;
        display: none;
    }
    #followup-input {
        width: 1fr;
        height: 3;
    }
    #followup-send-btn {
        min-width: 10;
        height: 3;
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
        self._session = None
        self._model_id: str | None = None
        self._reasoning: str | None = None
        self._busy = False
        self._streaming_widget: Static | None = None
        self._response_buf: list[str] = []
        self._got_first_token = False
        self._input_tokens = 0
        self._output_tokens = 0
        self._t0 = 0.0
        self._step_mode: str | None = None
        self._step_index = 0
        self._workspace_mgr = BenchmarkWorkspace()
        self._verina_loader = VerinaLoader()
        self._predefined_loader = PredefinedTaskLoader()
        self._verina_ids: list[str] = []
        self._input_mode = "rust_code"
        self._reasoning_widget: Static | None = None
        self._reasoning_buf: list[str] = []
        self._container: VerticalScroll | None = None
        self._tool_names: dict[str, str] = {}  # tool_call_id -> tool_name
        self._pending_writes: dict[str, str] = {}  # tool_call_id -> content
        self._pending_edits: dict[str, dict[str, str]] = {}  # call_id -> {old_str, new_str}
        self._live_output_widget: Static | None = None
        self._live_output_lines: list[str] = []
        self._bench_log_file: io.TextIOWrapper | None = None
        self._running_started_at: float | None = None
        self._running_timer: Timer | None = None
        self._progress_total_steps = 0
        self._progress_completed_steps = 0
        self._benchmark_active = False
        self._active_benchmark_name = ""
        self._active_workspace: Path | None = None
        self._manual_end_requested = False
        self._benchmark_metrics_collector: BenchmarkMetricsCollector | None = None
        self._benchmark_pipeline_state: Any = None
        self._benchmark_verina_id: str | None = None
        self._run_input_tokens_total = 0
        self._run_output_tokens_total = 0
        self._last_llm_turn_elapsed_seconds = 0.0
        self._current_stream_handler: BenchmarkStreamHandler | None = None

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header()

        yield Static("Starting…", id="status-bar")

        with Horizontal(id="config-row"):
            with Horizontal(id="idle-panel"):
                yield Input(
                    placeholder="benchmark-name",
                    id="bench-name",
                )
                with RadioSet(id="mode-radio"):
                    yield RadioButton("Rust Code", value=True, id="rb-rust")
                    yield RadioButton("Natural Language", id="rb-nl")
                    yield RadioButton("Verina", id="rb-verina")
                    yield RadioButton("Predefined Task", id="rb-predefined")
                yield Select(
                    [],
                    prompt="Select verina benchmark…",
                    id="verina-select",
                    disabled=True,
                )
                yield Select(
                    [],
                    prompt="Select predefined task…",
                    id="predefined-select",
                    disabled=True,
                )
            with Horizontal(id="running-panel"):
                with Horizontal(id="title-wrap"):
                    yield Static("", id="running-title")
                with Horizontal(id="progress-wrap"):
                    yield ProgressBar(total=100, show_eta=False, id="mode-progress")
                yield Static("0% · 00:00", id="run-meta")
            with Horizontal(id="run-control"):
                yield Button("▶ Run", id="run-btn", variant="success")
        yield TextArea(
            id="input-area",
            language="rust",
            theme="monokai",
            show_line_numbers=True,
            soft_wrap=True,
        )
        with VerticalScroll(id="output-container"):
            yield Static(
                "[dim] Configure a benchmark name, select mode, and press Run.[/dim]",
                id="welcome-msg",
            )
        with Horizontal(id="followup-row"):
            yield Input(
                placeholder="Continue this benchmark conversation…",
                id="followup-input",
            )
            yield Button("Send", id="followup-send-btn", variant="primary")
        yield Footer()
        with Container(id="boot-overlay"):
            with Vertical(id="boot-card"):
                yield LoadingIndicator()
                yield Label("Connecting to GitHub SDK...", id="boot-message")

    # ------------------------------------------------------------------
    # Boot
    # ------------------------------------------------------------------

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
            self._set_boot_message("Checking GitHub token...")

            # Load environment
            try:
                from dotenv import load_dotenv

                load_dotenv(str(Path(__file__).resolve().parent.parent.parent / ".env"))
            except ImportError:
                pass

            token = os.environ.get("GITHUB_TOKEN")
            if not token:
                status.update(
                    "[red]✘ GITHUB_TOKEN not found.[/red]  "
                    "Add it to [b].env[/b] in the project root."
                )
                return

            self._set_boot_message("Connecting to GitHub SDK...")

            # Start SDK - CopilotClient reads token from environment and validates auth
            try:
                self._client = CopilotClient()
                await self._client.start()
            except Exception as exc:
                status.update(f"[red]✘ Failed to start Copilot: {escape(str(exc))}[/red]")
                return

            self._set_boot_message("Loading GitHub username and model config...")

            # Get GitHub username for display
            user = self._fetch_github_user(token) or "token"
            _log({"event": "benchmark_tui_authenticated", "user": user}, source="benchmark")

            # Read model config from the already-initialised client (avoids
            # showing "default" when config.yaml exists but was just created).
            self._model_id = self._client.model_name
            self._reasoning = self._client._reasoning_effort

            model_label = self._model_id
            status.update(
                f"[green]✔[/green] Authenticated as [b]{escape(user)}[/b]  "
                f"· model: [b]{escape(model_label)}[/b]"
            )

            self._set_boot_message("Loading Verina benchmark index...")

            # Load verina benchmarks
            self._verina_ids = self._verina_loader.list_ids()
            sel = self.query_one("#verina-select", Select)
            sel.set_options([(vid, vid) for vid in self._verina_ids])
            psel = self.query_one("#predefined-select", Select)
            pre_tasks = self._predefined_loader.list_tasks()
            psel.set_options([(t.task_id, f"{t.name} — {t.task_id}") for t in pre_tasks])
            self._update_run_button_state()
        finally:
            self._hide_boot_overlay()

    @staticmethod
    def _fetch_github_user(token: str) -> str | None:
        req = urllib.request.Request(
            "https://api.github.com/user",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read())
                login = data.get("login")
                return login if isinstance(login, str) else None
        except Exception:
            return None

    def _get_benchmark_name(self) -> str:
        """Return the trimmed benchmark name from the input field."""
        return self.query_one("#bench-name", Input).value.strip()

    def _update_run_button_state(self) -> None:
        """Keep the top controls in sync with benchmark lifecycle state."""
        idle_panel = self.query_one("#idle-panel", Horizontal)
        running_panel = self.query_one("#running-panel", Horizontal)
        run_button = self.query_one("#run-btn", Button)
        run_meta = self.query_one("#run-meta", Static)
        running_title = self.query_one("#running-title", Static)
        welcome = self.query_one("#welcome-msg", Static)
        mode_progress = self.query_one("#mode-progress", ProgressBar)
        bench_name = self.query_one("#bench-name", Input)
        mode_radio = self.query_one("#mode-radio", RadioSet)
        sel = self.query_one("#verina-select", Select)
        psel = self.query_one("#predefined-select", Select)
        ta = self.query_one("#input-area", TextArea)
        followup_row = self.query_one("#followup-row", Horizontal)
        followup_input = self.query_one("#followup-input", Input)
        followup_send = self.query_one("#followup-send-btn", Button)

        show_setup = not self._benchmark_active
        show_verina = show_setup and self._input_mode == "verina"
        show_predefined = show_setup and self._input_mode == "predefined_task"
        show_followup = self._benchmark_active and not self._busy

        idle_panel.display = show_setup
        running_panel.display = self._benchmark_active
        welcome.display = show_setup

        bench_name.disabled = not show_setup
        bench_name.display = show_setup
        mode_radio.disabled = not show_setup
        mode_radio.display = show_setup

        if show_verina:
            sel.add_class("show")
        else:
            sel.remove_class("show")
        sel.display = show_verina
        sel.disabled = not show_verina

        if show_predefined:
            psel.add_class("show")
        else:
            psel.remove_class("show")
        psel.display = show_predefined
        psel.disabled = not show_predefined

        hide_ta = self._input_mode in ("verina", "predefined_task")
        ta.display = show_setup and not hide_ta
        ta.disabled = not show_setup or hide_ta

        followup_row.display = show_followup
        followup_input.disabled = not show_followup
        followup_send.disabled = not show_followup

        if self._benchmark_active:
            run_button.label = "■ End"
            run_button.variant = "error"
            run_button.disabled = False
            running_title.update(self._active_benchmark_name or "Benchmark")
            mode_progress.display = True
            if self._running_started_at is None:
                run_meta.update("00:00")
        else:
            run_button.label = "▶ Run"
            run_button.variant = "success"
            run_button.disabled = self._busy
            running_title.update("")
            run_meta.update("00:00")
            mode_progress.display = False
            mode_progress.update(total=100, progress=0)

    def _set_benchmark_active(self, active: bool, *, benchmark_name: str = "") -> None:
        """Flip between setup mode and an active benchmark session."""
        self._benchmark_active = active
        if benchmark_name:
            self._active_benchmark_name = benchmark_name
        elif not active:
            self._active_benchmark_name = ""

        if active:
            if self._running_started_at is None:
                self._running_started_at = time.monotonic()
            if self._running_timer:
                self._running_timer.stop()
            self._running_timer = self.set_interval(1.0, self._update_running_elapsed)
        else:
            if self._running_timer:
                self._running_timer.stop()
                self._running_timer = None
            self._running_started_at = None

        self._update_run_button_state()

    def _request_followup_send(self) -> None:
        """Send a user follow-up into the active benchmark session."""
        if self._busy:
            self.notify("Wait for the current agent turn to finish.", severity="warning")
            return
        if not self._benchmark_active or self._session is None:
            self.notify("Start a benchmark before sending a follow-up.", severity="warning")
            return
        prompt = self.query_one("#followup-input", Input).value.strip()
        if not prompt:
            self.notify("Enter a follow-up message.", severity="warning")
            return
        self._send_followup(prompt)

    def _request_benchmark_end(self) -> None:
        """End the current benchmark and return to setup mode."""
        if not self._benchmark_active:
            return
        self._manual_end_requested = True
        self.query_one("#followup-input", Input).value = ""
        if self._busy:
            self.notify("Ending benchmark...", severity="warning")
            self.workers.cancel_group(self, "benchmark")
            return
        self._finalize_benchmark_end()

    def _finalize_benchmark_end(self) -> None:
        """Reset benchmark-scoped state after an explicit end action."""
        if self._active_workspace is not None:
            try:
                with (self._active_workspace / "benchmark.log").open("a", encoding="utf-8") as f:
                    f.write("\n=== Benchmark ended manually ===\n")
            except Exception:
                pass
        self._busy = False
        self._manual_end_requested = False
        self._session = None
        self._active_workspace = None
        self._benchmark_metrics_collector = None
        self._benchmark_pipeline_state = None
        self._benchmark_verina_id = None
        self._progress_total_steps = 0
        self._progress_completed_steps = 0
        self.query_one("#mode-progress", ProgressBar).update(total=100, progress=0)
        self._set_benchmark_active(False)
        self.query_one("#bench-name", Input).value = ""
        self.query_one("#input-area", TextArea).clear()
        self._reset_output_container()

    def _reset_output_container(self) -> None:
        """Clear benchmark output while keeping the welcome message widget."""
        container = self.query_one("#output-container", VerticalScroll)
        to_remove = [child for child in container.children if child.id != "welcome-msg"]
        if not to_remove:
            return

        async def _do_reset() -> None:
            await container.remove_children(to_remove)
            container.scroll_home(animate=False)

        self.call_later(_do_reset)

    def _request_benchmark_start(self) -> None:
        """Validate required fields before launching a benchmark run."""
        if self._busy:
            self.notify("A benchmark is still running.", severity="warning")
            return
        if self._benchmark_active:
            self.notify(
                "End the current benchmark before starting another one.", severity="warning"
            )
            return

        name = self._get_benchmark_name()
        if not name:
            self.notify("Enter a benchmark name.", severity="warning")
            self._update_run_button_state()
            return

        existing = self._workspace_mgr.base_dir / name
        if existing.exists():
            self.notify(
                f"Benchmark '{name}' already exists under benchmarks/. Choose a different name.",
                severity="error",
            )
            self._update_run_button_state()
            return

        self._start_benchmark()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        btn_id = event.pressed.id
        sel = self.query_one("#verina-select", Select)
        psel = self.query_one("#predefined-select", Select)
        ta = self.query_one("#input-area", TextArea)

        def _hide_preset_selects() -> None:
            sel.remove_class("show")
            sel.display = False
            sel.disabled = True
            psel.remove_class("show")
            psel.display = False
            psel.disabled = True

        if btn_id == "rb-rust":
            self._input_mode = "rust_code"
            _hide_preset_selects()
            ta.display = True
            ta.disabled = False
            ta.language = "rust"
        elif btn_id == "rb-nl":
            self._input_mode = "natural_language"
            _hide_preset_selects()
            ta.display = True
            ta.disabled = False
            ta.language = "markdown"
        elif btn_id == "rb-verina":
            self._input_mode = "verina"
            _hide_preset_selects()
            sel.add_class("show")
            sel.display = True
            sel.disabled = False
            ta.display = False
            ta.disabled = True
        elif btn_id == "rb-predefined":
            self._input_mode = "predefined_task"
            _hide_preset_selects()
            psel.add_class("show")
            psel.display = True
            psel.disabled = False
            ta.display = False
            ta.disabled = True
        self._update_run_button_state()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run-btn":
            if self._benchmark_active:
                self._request_benchmark_end()
            else:
                self._request_benchmark_start()
        if event.button.id == "followup-send-btn":
            self._request_followup_send()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Enable/disable run button based on benchmark name."""
        if event.input.id == "bench-name":
            self._update_run_button_state()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Submit follow-up messages with Enter."""
        if event.input.id == "followup-input":
            self._request_followup_send()

    def _update_running_elapsed(self) -> None:
        """Update elapsed benchmark runtime while a run is active."""
        if self._running_started_at is None or not self._benchmark_active:
            return
        elapsed = int(time.monotonic() - self._running_started_at)
        minutes, seconds = divmod(elapsed, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            elapsed_text = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        else:
            elapsed_text = f"{minutes:02d}:{seconds:02d}"
        self.query_one("#run-meta", Static).update(elapsed_text)

    def _set_progress_completed_steps(self, completed_steps: int) -> None:
        """Update the determinate progress bar based on completed pipeline steps."""
        total = self._progress_total_steps
        if total <= 0:
            return
        clamped = max(0, min(completed_steps, total))
        self._progress_completed_steps = clamped
        percent = (clamped / total) * 100
        self.query_one("#mode-progress", ProgressBar).update(total=100, progress=percent)
        elapsed_text = "00:00"
        if self._running_started_at is not None:
            elapsed = int(time.monotonic() - self._running_started_at)
            minutes, seconds = divmod(elapsed, 60)
            hours, minutes = divmod(minutes, 60)
            elapsed_text = (
                f"{hours:02d}:{minutes:02d}:{seconds:02d}"
                if hours
                else f"{minutes:02d}:{seconds:02d}"
            )
        self.query_one("#run-meta", Static).update(elapsed_text)

    # ------------------------------------------------------------------
    # Benchmark entry point
    # ------------------------------------------------------------------

    @work(exclusive=True, group="benchmark")
    async def _start_benchmark(self) -> None:
        name = self.query_one("#bench-name", Input).value.strip()
        mode = self._input_mode
        container = self.query_one("#output-container", VerticalScroll)
        verina_id: str | None = None
        predefined_task_id: str | None = None
        text = ""

        if mode == "verina":
            sel = self.query_one("#verina-select", Select)
            selected = sel.value
            if not isinstance(selected, str):
                self.notify("Select a verina benchmark.", severity="warning")
                return
            verina_id = selected
        elif mode == "predefined_task":
            psel = self.query_one("#predefined-select", Select)
            picked = psel.value
            if not isinstance(picked, str):
                self.notify("Select a predefined task.", severity="warning")
                return
            predefined_task_id = picked
        else:
            text = self.query_one("#input-area", TextArea).text.strip()
            if not text:
                self.notify("Enter Rust code or a description.", severity="warning")
                return

        self._busy = True
        self._manual_end_requested = False
        self._active_workspace = None
        self._benchmark_metrics_collector = None
        self._benchmark_pipeline_state = None
        self._benchmark_verina_id = None
        self._run_input_tokens_total = 0
        self._run_output_tokens_total = 0
        self._set_benchmark_active(True, benchmark_name=name)

        try:
            if mode == "verina":
                assert verina_id is not None
                await self._do_benchmark_verina(name, verina_id, container)
            elif mode == "predefined_task":
                assert predefined_task_id is not None
                await self._do_benchmark_predefined(name, predefined_task_id, container)
            else:
                await self._do_benchmark(name, text, mode, container)
        except (WorkerCancelled, asyncio.CancelledError):
            if self._manual_end_requested:
                self._mount_output(
                    "[bold yellow]Benchmark ended by user.[/bold yellow]", "session-msg"
                )
            raise
        finally:
            if self._bench_log_file and not self._bench_log_file.closed:
                self._bench_log_file.close()
            self._bench_log_file = None
            self._busy = False
            if self._manual_end_requested or self._session is None:
                self._finalize_benchmark_end()
            else:
                self._update_run_button_state()

    @work(exclusive=True, group="benchmark")
    async def _send_followup(self, prompt: str) -> None:
        """Continue the active benchmark session with user input."""
        container = self.query_one("#output-container", VerticalScroll)
        session = self._session
        if not self._benchmark_active or session is None:
            self.notify("No active benchmark session to continue.", severity="warning")
            return

        self._busy = True
        self._manual_end_requested = False
        self._update_run_button_state()
        self.query_one("#followup-input", Input).value = ""

        await container.mount(
            Static(f"[bold cyan]You:[/bold cyan] {escape(prompt)}", classes="user-msg")
        )
        container.scroll_end(animate=False)

        if self._active_workspace is not None:
            self._bench_log_file = open(
                self._active_workspace / "benchmark.log", "a", encoding="utf-8"
            )
            self._bench_log("")
            self._bench_log(f"User: {prompt}")

        try:
            await self._run_session_turn(prompt, container)
            if self._active_workspace is not None and self._benchmark_pipeline_state is not None:
                await self._persist_benchmark_result(
                    self._active_workspace,
                    self._benchmark_pipeline_state,
                )
        except (WorkerCancelled, asyncio.CancelledError):
            if self._manual_end_requested:
                self._mount_output(
                    "[bold yellow]Benchmark ended by user.[/bold yellow]", "session-msg"
                )
            raise
        finally:
            if self._bench_log_file and not self._bench_log_file.closed:
                self._bench_log_file.close()
            self._bench_log_file = None
            self._busy = False
            if self._manual_end_requested:
                self._finalize_benchmark_end()
            else:
                self._update_run_button_state()

    # ------------------------------------------------------------------
    # Rust code / natural language benchmark
    # ------------------------------------------------------------------

    async def _do_benchmark(
        self,
        name: str,
        input_text: str,
        mode: str,
        container: VerticalScroll,
    ) -> None:
        # Create workspace
        try:
            ws = self._workspace_mgr.create(name, input_type=mode, overwrite=True)
        except Exception as exc:
            await container.mount(
                Static(f"[red]Workspace error: {escape(str(exc))}[/red]", classes="user-msg")
            )
            return
        self._active_workspace = ws

        # Write input
        if mode == "rust_code":
            (ws / "src" / "lib.rs").write_text(input_text, encoding="utf-8")
            (ws / "input.rs").write_text(input_text, encoding="utf-8")
            system_prompt = _RUST_CODE_PROMPT.format(max_retries=3)
            user_prompt = "The Rust code has been written to src/lib.rs. Begin the pipeline."
        else:
            (ws / "input.rs").write_text(input_text, encoding="utf-8")
            system_prompt = _NATURAL_LANGUAGE_PROMPT.format(max_retries=3)
            user_prompt = f"Problem description:\n\n{input_text}"

        await container.mount(
            Static(
                f"[bold cyan]Benchmark:[/bold cyan] {escape(name)} ({mode})",
                classes="user-msg",
            )
        )
        await container.mount(Static(f"[dim]Workspace: {ws}[/dim]\n", classes="meta-msg"))
        container.scroll_end(animate=False)

        self._benchmark_verina_id = None
        await self._run_session(ws, system_prompt, user_prompt, mode, container)

    # ------------------------------------------------------------------
    # Verina benchmark
    # ------------------------------------------------------------------

    async def _do_benchmark_verina(
        self,
        name: str,
        verina_id: str,
        container: VerticalScroll,
    ) -> None:
        # Load verina entry
        try:
            entry = self._verina_loader.load(verina_id)
        except FileNotFoundError as exc:
            await container.mount(Static(f"[red]{escape(str(exc))}[/red]", classes="user-msg"))
            return

        # Create workspace and populate from verina
        try:
            ws = self._workspace_mgr.create(name, input_type="verina", overwrite=True)
            self._verina_loader.to_workspace(entry, ws)
        except Exception as exc:
            await container.mount(
                Static(f"[red]Workspace error: {escape(str(exc))}[/red]", classes="user-msg")
            )
            return
        self._active_workspace = ws

        sig = entry.signature
        params_list = sig.get("parameters", {})
        param_names = params_list.get("param_name", [])
        param_types = params_list.get("param_type", [])
        sig_str = (
            f"{sig.get('name', '?')}"
            f"({', '.join(f'{n}: {t}' for n, t in zip(param_names, param_types))})"
            f" -> {sig.get('return_type', '?')}"
        )

        system_prompt = _VERINA_PROMPT.format(
            description=entry.description,
            signature=sig_str,
            max_retries=3,
        )
        user_prompt = (
            f"Verina benchmark {verina_id} ({entry.difficulty}) has been loaded.\n"
            "Read the Lean skeleton from proofs/lean_code.lean and implement the solution."
        )

        await container.mount(
            Static(
                f"[bold cyan]Verina:[/bold cyan] {escape(verina_id)} ({entry.difficulty})",
                classes="user-msg",
            )
        )
        await container.mount(
            Static(f"[dim]{escape(entry.description[:200])}[/dim]", classes="meta-msg")
        )
        container.scroll_end(animate=False)

        self._benchmark_verina_id = verina_id
        await self._run_session(ws, system_prompt, user_prompt, "verina", container)

    async def _do_benchmark_predefined(
        self,
        name: str,
        task_id: str,
        container: VerticalScroll,
    ) -> None:
        try:
            task = self._predefined_loader.resolve(task_id)
        except (FileNotFoundError, ValueError) as exc:
            await container.mount(Static(f"[red]{escape(str(exc))}[/red]", classes="user-msg"))
            return

        try:
            ws = self._workspace_mgr.create(name, input_type=task.input_type, overwrite=True)
            PredefinedTaskLoader.materialize(ws, task)
        except Exception as exc:
            await container.mount(
                Static(f"[red]Workspace error: {escape(str(exc))}[/red]", classes="user-msg")
            )
            return
        self._active_workspace = ws

        pipeline_mode = pipeline_mode_for_predefined(task)
        if task.input_type in ("rust_code", "cargo_crate"):
            system_prompt = _RUST_CODE_PROMPT.format(max_retries=3)
            user_prompt = "The Rust code has been written to src/lib.rs. Begin the pipeline."
        else:
            system_prompt = _NATURAL_LANGUAGE_PROMPT.format(max_retries=3)
            body = (ws / "input.rs").read_text(encoding="utf-8")
            user_prompt = f"Problem description:\n\n{body}"

        await container.mount(
            Static(
                f"[bold cyan]Predefined task:[/bold cyan] {escape(task.name)} ({escape(task.task_id)})",
                classes="user-msg",
            )
        )
        await container.mount(Static(f"[dim]Workspace: {ws}[/dim]\n", classes="meta-msg"))
        container.scroll_end(animate=False)

        self._benchmark_verina_id = None
        await self._run_session(ws, system_prompt, user_prompt, pipeline_mode, container)

    # ------------------------------------------------------------------
    # Session runner (shared by all modes)
    # ------------------------------------------------------------------

    async def _run_session(
        self,
        workspace: Path,
        system_prompt: str,
        user_prompt: str,
        mode: str,
        container: VerticalScroll,
    ) -> None:
        """Create a Copilot session with tools and run a single prompt."""
        # Open benchmark log file
        log_path = workspace / "benchmark.log"
        self._bench_log_file = open(log_path, "w", encoding="utf-8")
        self._bench_log(f"=== Benchmark started: {workspace.name} ({mode}) ===")
        self._bench_log(f"Workspace: {workspace}")
        self._bench_log(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        self._bench_log(f"Model: {self._model_id}")
        self._bench_log(f"Reasoning effort: {self._reasoning}")
        self._bench_log(f"System prompt:\n```md\n{system_prompt}\n```")
        self._bench_log("")

        self._run_input_tokens_total = 0
        self._run_output_tokens_total = 0
        metrics_collector = BenchmarkMetricsCollector()
        self._benchmark_metrics_collector = metrics_collector
        tools, pipeline_state = create_benchmark_tools(
            workspace,
            on_output=self._on_tool_output,
            specialist_runner=self._make_specialist_runner(workspace),
            metrics=metrics_collector,
        )
        self._benchmark_pipeline_state = pipeline_state

        steps = _PIPELINE_STEPS.get(mode, ["Start benchmark.", "Summarise pass/fail status."])
        prompt_preview = " ".join(user_prompt.strip().split())
        prompt_preview = prompt_preview[:120] + ("…" if len(prompt_preview) > 120 else "")

        self._step_mode = mode
        self._step_index = 1
        self._progress_total_steps = len(steps)
        self._set_progress_completed_steps(0)
        await container.mount(
            Static(
                f"[bold yellow]Step {self._step_index}/{len(steps)}:[/bold yellow] {escape(steps[self._step_index - 1])}",
                classes="meta-msg",
            )
        )

        session_cfg: dict[str, Any] = {
            "model": self._model_id or "gpt-4.1",
            "streaming": True,
            "system_prompt": system_prompt,
            "tools": tools,
            "on_permission_request": PermissionHandler.approve_all,
        }

        skill_root = Path(__file__).resolve().parents[2] / ".github" / "skills"
        if skill_root.is_dir():
            # SDK skill directories expect parent dirs containing <skill-name>/SKILL.md.
            session_cfg["skill_directories"] = [str(skill_root)]

        session_cfg["custom_agents"] = custom_agents_config()

        if self._reasoning:
            session_cfg["reasoning_effort"] = self._reasoning

        try:
            self._session = await self._client.create_session(session_cfg)  # type: ignore[union-attr]
        except Exception as exc:
            await container.mount(
                Static(
                    f"[red]Session error: {escape(str(exc))}[/red]",
                    classes="assistant-msg",
                )
            )
            if self._bench_log_file and not self._bench_log_file.closed:
                self._bench_log_file.close()
            self._bench_log_file = None
            return

        assert self._session is not None
        self._session.on(self._on_stream_event)
        await self._run_session_turn(user_prompt, container)
        await self._persist_benchmark_result(workspace, pipeline_state)
        if self._bench_log_file and not self._bench_log_file.closed:
            self._bench_log_file.close()
        self._bench_log_file = None

    def _make_specialist_runner(
        self, workspace: Path
    ) -> Callable[[str, str], Awaitable[dict[str, Any]]]:
        """Create a callable that runs a prompt through a dedicated custom-agent session."""

        async def _run(agent_name: str, prompt: str) -> dict[str, Any]:
            if self._client is None:
                return {"content": "", "error": "No Copilot client available."}

            session_cfg: dict[str, Any] = {
                "model": self._model_id or "gpt-4.1",
                "streaming": True,
                "agent": agent_name,
                "custom_agents": custom_agents_config(),
                "on_permission_request": PermissionHandler.approve_all,
            }
            skill_root = Path(__file__).resolve().parents[2] / ".github" / "skills"
            if skill_root.is_dir():
                session_cfg["skill_directories"] = [str(skill_root)]
            if self._reasoning:
                session_cfg["reasoning_effort"] = self._reasoning

            response_parts: list[str] = []
            session = None
            try:
                session = await self._client.create_session(session_cfg)  # type: ignore[union-attr]

                def _on_event(event: Any) -> None:
                    etype = event.type
                    if etype == SessionEventType.ASSISTANT_MESSAGE_DELTA:
                        response_parts.append(getattr(event.data, "delta_content", "") or "")
                    elif etype == SessionEventType.ASSISTANT_MESSAGE and not response_parts:
                        response_parts.append(getattr(event.data, "content", "") or "")

                session.on(_on_event)
                await session.send_and_wait({"prompt": prompt}, timeout=600)
                return {"content": "".join(response_parts).strip()}
            except Exception as exc:
                return {"content": "", "error": str(exc)}
            finally:
                if session is not None and hasattr(session, "disconnect"):
                    try:
                        await session.disconnect()
                    except Exception:
                        pass

        return _run

    async def _run_session_turn(self, prompt: str, container: VerticalScroll) -> None:
        """Run one prompt against the current session and update the UI/log state."""
        if self._session is None:
            raise RuntimeError("No active Copilot session.")

        self._container = container
        self._streaming_widget = None
        self._reasoning_widget = None
        self._reasoning_buf = []
        self._response_buf = []
        self._got_first_token = False
        self._t0 = time.monotonic()
        self._input_tokens = 0
        self._output_tokens = 0
        self._current_stream_handler = BenchmarkStreamHandler(
            bridge=TextualBenchmarkBridge(self),
            step_mode=self._step_mode or "rust_code",
            bench_log=self._bench_log,
        )

        try:
            await self._session.send_and_wait({"prompt": prompt}, timeout=1200)
        except (WorkerCancelled, asyncio.CancelledError):
            raise
        except Exception as exc:
            await container.mount(
                Static(
                    f"[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]",
                    classes="assistant-msg",
                )
            )
            self._bench_log(f"ERROR: {exc}")
            _log({"event": "benchmark_error", "error": str(exc)}, source="benchmark")
        finally:
            elapsed = time.monotonic() - self._t0
            self._last_llm_turn_elapsed_seconds = float(elapsed)
            self._run_input_tokens_total += self._input_tokens
            self._run_output_tokens_total += self._output_tokens
            if self._current_stream_handler is not None:
                self._response_buf = list(self._current_stream_handler.state.response_buf)
            model_used = self._model_id or "gpt-4.1"
            response_text = "".join(self._response_buf)
            _log(
                {
                    "event": "benchmark_session_done",
                    "workspace": str(self._active_workspace) if self._active_workspace else "",
                    "model": model_used,
                    "response_length": len(response_text),
                    "input_tokens": self._input_tokens,
                    "output_tokens": self._output_tokens,
                    "elapsed_seconds": round(elapsed, 3),
                },
                source="benchmark",
            )

            self._streaming_widget = None
            self._reasoning_widget = None
            self._reasoning_buf = []
            self._step_mode = None
            self._step_index = 0
            self._set_progress_completed_steps(self._progress_total_steps)
            self._progress_total_steps = 0
            self._container = None
            self._tool_names = {}
            self._pending_writes = {}
            self._pending_edits = {}
            self._live_output_widget = None
            self._live_output_lines = []

            # Mark the turn as complete while keeping the benchmark session active.
            self._bench_log(f"\n=== Agent turn finished: {elapsed:.1f}s ===")

            # Meta line
            meta_parts = [f"{elapsed:.1f}s"]
            if self._input_tokens or self._output_tokens:
                meta_parts.append(f"{self._input_tokens:d} → {self._output_tokens:d} tokens")
            if container.is_attached:
                await container.mount(
                    Static(f"[dim]{' · '.join(meta_parts)}[/dim]", classes="meta-msg")
                )

            if container.is_attached:
                container.scroll_end(animate=False)

    async def _persist_benchmark_result(self, workspace: Path, pipeline_state: Any) -> None:
        """Persist benchmark metadata after each agent turn (full metrics schema)."""
        cfg = BenchmarkWorkspace.load_config(workspace)
        collector = self._benchmark_metrics_collector or BenchmarkMetricsCollector()
        cov_t0 = time.monotonic()
        cov_info = await collect_llvm_cov_metrics(workspace)
        collector.add_coverage_time(time.monotonic() - cov_t0)

        wall: float | None = None
        if self._running_started_at is not None:
            wall = time.monotonic() - self._running_started_at

        payload = build_metrics_payload(
            workspace=workspace,
            benchmark_name=cfg.name,
            input_type=cfg.input_type,
            model=self._model_id or "gpt-4.1",
            verina_id=self._benchmark_verina_id,
            task_definition_id=cfg.task_id,
            pipeline_summary=pipeline_state.summary(),
            collector=collector,
            elapsed_seconds_total=wall,
            elapsed_seconds_llm_turn=float(self._last_llm_turn_elapsed_seconds),
            input_tokens_run=self._run_input_tokens_total,
            output_tokens_run=self._run_output_tokens_total,
            response_length=len(self._response_buf),
            coverage_info=cov_info,
        )
        if cfg.save_metrics:
            self._workspace_mgr.save_result(workspace, payload)
        self._workspace_mgr.save_pipeline_log(workspace, pipeline_state)

    def _set_step(self, step_index: int) -> None:
        if not self._container or not self._step_mode:
            return
        steps = _PIPELINE_STEPS.get(self._step_mode, [])
        if not steps:
            return
        if step_index <= self._step_index or step_index > len(steps):
            return
        self._set_progress_completed_steps(step_index - 1)
        self._step_index = step_index
        step_widget = Static(
            f"\n[bold yellow]Step {self._step_index}/{len(steps)}:[/bold yellow] {escape(steps[self._step_index - 1])}",
            classes="meta-msg",
        )
        self._mount_widget(step_widget)

    # ------------------------------------------------------------------
    # Streaming helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_markup(text: str) -> str:
        """Remove common Rich style tags while preserving source-like bracket syntax."""
        # Keep Rust attributes like `#[test]` and bracketed code snippets intact.
        return re.sub(r"(?<!#)\[/?[A-Za-z0-9_# -]+\]", "", text)

    def _bench_log(self, text: str) -> None:
        """Append a plain-text line to the benchmark log file."""
        f = self._bench_log_file
        if f is None or f.closed:
            return
        try:
            f.write(self._strip_markup(text) + "\n")
            f.flush()
        except Exception:
            pass

    def _mount_output(self, content: str, css_class: str = "tool-msg") -> None:
        """Create a Static widget, log its content, and mount into output container."""
        self._bench_log(content)
        self._mount_widget(Static(content, classes=css_class))

    def _mount_widget(self, widget: Static) -> None:
        """Mount a pre-built Static widget into the output container."""
        container = self._container
        if not container:
            return

        async def _do_mount() -> None:
            await container.mount(widget)
            container.scroll_end(animate=False)

        self.call_later(_do_mount)

    def _scroll_output(self) -> None:
        """Schedule a scroll-to-end on the output container."""
        try:
            container = self.query_one("#output-container", VerticalScroll)
            container.scroll_end(animate=False)
        except Exception:
            pass

    def _on_stream_event(self, event: Any) -> None:
        if event.type == SessionEventType.ASSISTANT_USAGE:
            data = event.data
            self._input_tokens += int(getattr(data, "input_tokens", 0))
            self._output_tokens += int(getattr(data, "output_tokens", 0))
            return
        if self._current_stream_handler is not None:
            self._current_stream_handler(event)

    def _on_tool_output(self, line: str) -> None:
        """Handle a live output line from a running command tool.

        Called from within async subprocess readers (possibly off the
        Textual event-loop thread), so all widget mutations go through
        ``call_later`` to stay thread-safe.
        """
        self._bench_log(line)
        self._live_output_lines.append(line)
        # Show last N lines to keep the widget manageable
        display_lines = self._live_output_lines[-50:]
        prefix = ""
        if len(self._live_output_lines) > 50:
            prefix = f"… ({len(self._live_output_lines) - 50} lines above)\n"
        text = prefix + "\n".join(display_lines)
        markup = f"[dim]{escape(text)}[/dim]"

        if self._live_output_widget is not None:
            widget = self._live_output_widget
            try:
                self.call_later(lambda: widget.update(markup))
            except Exception:
                pass
        else:
            self._live_output_widget = Static(markup, classes="tool-result-msg")
            self._mount_widget(self._live_output_widget)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _DELETED_BLOCK_START(self) -> None:
        """Removed dead code marker — see git history."""
        _ = self

    def _format_tool_start_REMOVED(self, tool_name: str, args: Any) -> str:
        """Format tool invocation start for pretty TUI display."""
        icon = self._TOOL_ICONS.get(tool_name, "⚙")
        args_dict = self._parse_tool_args(args)

        if tool_name == "read_file":
            path = args_dict.get("path", "?")
            return f"\n{icon} [bold]Reading[/bold] [cyan]{escape(path)}[/cyan]"

        if tool_name == "subagent_generate_rust_tests":
            unit_path = args_dict.get("unit_tests_path", "tests/test_unit.rs")
            prop_path = args_dict.get("prop_tests_path", "tests/test_prop.rs")
            return (
                f"\n{icon} [bold blue]Subagents[/bold blue] Rust Test Generators in progress… "
                f"[dim]→ {escape(unit_path)}, {escape(prop_path)}[/dim]"
            )

        if tool_name == "subagent_write_rust_tests":
            path = args_dict.get("tests_path", "tests/test_unit.rs")
            return (
                f"\n{icon} [bold blue]Subagent[/bold blue] Rust Test Writer in progress… "
                f"[dim]→ {escape(path)}[/dim]"
            )

        if tool_name == "subagent_write_rust_property_tests":
            path = args_dict.get("tests_path", "tests/test_prop.rs")
            return (
                f"\n{icon} [bold blue]Subagent[/bold blue] Rust Property Test Writer in progress… "
                f"[dim]→ {escape(path)}[/dim]"
            )

        if tool_name == "subagent_add_hax_annotations":
            path = args_dict.get("spec_path", "specs/hax_annotations.txt")
            return (
                f"\n{icon} [bold blue]Subagent[/bold blue] Hax Annotator in progress… "
                f"[dim]→ {escape(path)}[/dim]"
            )

        if tool_name == "write_file":
            path = args_dict.get("path", "?")
            return f"\n{icon} [bold]Writing to[/bold] [cyan]{escape(path)}[/cyan]"

        if tool_name == "edit":
            path = args_dict.get("path", "?")
            return f"\n{icon} [bold]Editing[/bold] [cyan]{escape(path)}[/cyan]"

        if tool_name == "list_files":
            path = args_dict.get("path", ".")
            return f"\n{icon} [bold]Listing[/bold] [cyan]{escape(path)}[/cyan]"

        if tool_name == "cargo_build":
            return f"\n{icon} [bold]Running cargo build…[/bold]"

        if tool_name == "cargo_test":
            return f"\n{icon} [bold]Running cargo test…[/bold]"

        if tool_name == "cargo_hax_into_lean":
            return f"\n{icon} [bold]Translating Rust → Lean with hax…[/bold]"

        if tool_name == "lake_build":
            lean_dir = args_dict.get("lean_dir", "proofs")
            return f"\n{icon} [bold] Running lake build[/bold] in [cyan]{escape(lean_dir)}[/cyan]…"

        # Fallback for unknown tools
        args_str = ""
        if args_dict:
            try:
                args_str = json.dumps(args_dict, indent=None, default=str)
            except Exception:
                args_str = str(args_dict)
            args_str = self._truncate(args_str, 600)
        label = f"\n⚙ [bold yellow]Tool call:[/bold yellow] [b]{escape(tool_name)}[/b]"
        if args_str:
            label += f"\n[dim]{escape(args_str)}[/dim]"
        return label

    @staticmethod
    def _parse_tool_args(args: Any) -> dict[str, Any]:
        """Parse tool arguments into a dict from various SDK formats."""
        if not args:
            return {}
        if isinstance(args, dict):
            return args
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, ValueError):
                pass
        # Try extracting from object attributes
        result: dict[str, Any] = {}
        for attr in (
            "path",
            "content",
            "lean_dir",
            "description",
            "query",
            "old_str",
            "new_str",
            "tests_path",
            "unit_tests_path",
            "prop_tests_path",
            "spec_path",
        ):
            val = getattr(args, attr, None)
            if val is not None:
                result[attr] = val
        return result

    @staticmethod
    def _parse_tool_result(result_text: str) -> dict[str, Any]:
        """Try to parse tool result text as JSON dict."""
        if not result_text:
            return {}
        try:
            parsed = json.loads(result_text)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, ValueError):
            pass
        # Handle Python dict repr (e.g. {'key': 'value'})
        try:
            parsed = ast.literal_eval(result_text)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, SyntaxError):
            pass
        return {}

    def _format_tool_result(
        self,
        tool_name: str,
        result_text: str,
        *,
        written_content: str = "",
        edit_info: dict[str, str] | None = None,
    ) -> str:
        """Format tool result for pretty TUI display based on tool type."""
        parsed = self._parse_tool_result(result_text)

        # -- edit result: show mini diff --
        if tool_name == "edit":
            return self._format_edit_result(parsed, result_text, edit_info or {})

        # -- write_file result: show what was written --
        if tool_name == "write_file":
            status = parsed.get("status", "")
            path = parsed.get("path", "")
            if "error" in parsed:
                return f"[red]✘ Write failed: {escape(parsed['error'])}[/red]"
            header = (
                f"[green]✔ Written to[/green] [cyan]{escape(path)}[/cyan]"
                if status == "ok" and path
                else f"[green]✔[/green] {escape(tool_name)}"
            )
            if written_content:
                preview = self._truncate(written_content.strip(), 800)
                return (
                    f"{header}\n"
                    f"[dim]{'─' * 40}[/dim]\n"
                    f"[dim]{escape(preview)}[/dim]\n"
                    f"[dim]{'─' * 40}[/dim]"
                )
            return header

        # -- specialist subagent results --
        if tool_name in (
            "subagent_generate_rust_tests",
            "subagent_write_rust_tests",
            "subagent_write_rust_property_tests",
            "subagent_add_hax_annotations",
        ):
            if "error" in parsed:
                return f"[bold red]✘ Subagent blocked:[/bold red] {escape(str(parsed['error']))}"
            if parsed.get("exit_code") == 0:
                subagent = parsed.get("subagent", tool_name)
                details = []
                if "path" in parsed:
                    details.append(f"path={parsed['path']}")
                if "generated_tests" in parsed:
                    details.append(f"tests={parsed['generated_tests']}")
                if "annotated_functions" in parsed:
                    details.append(f"annotated={parsed['annotated_functions']}")
                if "spec_path" in parsed:
                    details.append(f"spec={parsed['spec_path']}")
                detail_text = f" [dim]({' | '.join(details)})[/dim]" if details else ""
                return f"[bold blue]▸ Subagent completed:[/bold blue] {escape(str(subagent))}{detail_text}"

        # -- list_files result: compact listing --
        if tool_name == "list_files":
            if "error" in parsed:
                return f"[red]✘ {escape(parsed['error'])}[/red]"
            entries = parsed.get("entries", [])
            path = parsed.get("path", ".")
            if entries:
                listing = "  ".join(entries[:30])
                extra = f" (+{len(entries) - 30} more)" if len(entries) > 30 else ""
                return (
                    f"[green]✔[/green] [dim]{escape(path)}/[/dim]\n"
                    f"[dim]{escape(listing)}{extra}[/dim]"
                )
            return f"[green]✔[/green] [dim]{escape(path)}/ (empty)[/dim]"

        # -- Command results (cargo_build, cargo_test, hax, lake) --
        if tool_name in ("cargo_build", "cargo_test", "cargo_hax_into_lean", "lake_build"):
            return self._format_command_result(tool_name, parsed, result_text)

        # -- Fallback --
        if result_text:
            truncated = self._truncate(result_text, 800)
            return (
                f"[bold yellow]{escape(tool_name)}:[/bold yellow]\n"
                f"[dim]{escape(truncated)}[/dim]"
            )
        return f"[bold yellow]{escape(tool_name)}:[/bold yellow] [dim](no output)[/dim]"

    def _format_command_result(self, tool_name: str, parsed: dict[str, Any], raw: str) -> str:
        """Format a command tool result with exit code awareness."""
        _CMD_LABELS = {
            "cargo_build": "Build",
            "cargo_test": "Tests",
            "cargo_hax_into_lean": "Hax translation",
            "lake_build": "Lean verification",
        }
        label = _CMD_LABELS.get(tool_name, tool_name)

        exit_code = parsed.get("exit_code")
        error_msg = parsed.get("error", "")

        # BLOCKED error (prerequisite not met)
        if error_msg and exit_code == -1:
            return f"[bold red]⛔ {escape(label)}:[/bold red] {escape(error_msg)}"

        # Exit code 0: success — show stdout
        if exit_code == 0:
            # Tools with live output stream already show stdout during execution.
            # Showing it again here leads to duplicated output.
            if tool_name in self._LIVE_OUTPUT_TOOLS:
                return f"[bold green]✔ {escape(label)} succeeded[/bold green]"

            stdout = parsed.get("stdout", "").strip()
            if stdout:
                preview = self._truncate(stdout, 1200)
                return (
                    f"[bold green]✔ {escape(label)} succeeded[/bold green]\n"
                    f"[dim]{escape(preview)}[/dim]"
                )
            return f"[bold green]✔ {escape(label)} succeeded[/bold green]"

        # Non-zero exit code: failure — show stderr
        if exit_code is not None and exit_code != 0:
            stderr = parsed.get("stderr", "").strip()
            stdout = parsed.get("stdout", "").strip()
            output = stderr or stdout or "(no output)"
            preview = self._truncate(output, 800)
            return (
                f"[bold red]✘ {escape(label)} failed[/bold red] "
                f"[dim](exit code {exit_code})[/dim]\n"
                f"[red]{escape(preview)}[/red]"
            )

        # Couldn't parse — show raw
        truncated = self._truncate(raw, 800)
        return (
            f"[bold yellow]{escape(tool_name)}:[/bold yellow]\n" f"[dim]{escape(truncated)}[/dim]"
        )

    def _format_edit_result(
        self,
        parsed: dict[str, Any],
        raw: str,
        edit_info: dict[str, str],
    ) -> str:
        """Format an edit tool result as a compact inline diff."""
        # Check for errors
        if "error" in parsed:
            return f"[red]✘ Edit failed: {escape(str(parsed['error']))}[/red]"

        old_str = edit_info.get("old_str", "")
        new_str = edit_info.get("new_str", "")

        if old_str or new_str:
            old_preview = self._truncate(old_str.strip(), 600)
            new_preview = self._truncate(new_str.strip(), 600)
            return (
                f"[green]✔ Edit applied[/green]\n"
                f"[dim]{'─' * 40}[/dim]\n"
                f"[red]- {escape(old_preview)}[/red]\n"
                f"[green]+ {escape(new_preview)}[/green]\n"
                f"[dim]{'─' * 40}[/dim]"
            )

        return "[green]✔ Edit applied[/green]"

    def _on_stream_event(self, event: Any) -> None:  # noqa: C901
        etype = event.type
        data = event.data

        # --- Token usage ---
        if etype == SessionEventType.ASSISTANT_USAGE:
            self._input_tokens += int(getattr(data, "input_tokens", 0))
            self._output_tokens += int(getattr(data, "output_tokens", 0))
            return

        # --- Step tracking (existing heuristic) ---
        step = self._step_from_tool_event(event)
        if step:
            self._set_step(step)

        # --- Turn boundaries (reset state, no UI noise) ---
        if etype == SessionEventType.ASSISTANT_TURN_START:
            self._streaming_widget = None
            self._response_buf = []
            self._got_first_token = False
            self._reasoning_widget = None
            self._reasoning_buf = []
            return

        if etype == SessionEventType.ASSISTANT_TURN_END:
            # Log final reasoning and response text
            if self._reasoning_buf:
                self._bench_log(f"Thinking: {''.join(self._reasoning_buf)}")
            if self._response_buf:
                self._bench_log(f"Agent: {''.join(self._response_buf)}")
            return

        # --- Reasoning (thinking) ---
        if etype == SessionEventType.ASSISTANT_REASONING_DELTA:
            text = getattr(data, "reasoning_text", "") or ""
            if text:
                self._reasoning_buf.append(text)
                full = "".join(self._reasoning_buf)
                if self._reasoning_widget:
                    self._reasoning_widget.update(
                        f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(full)}[/dim]"
                    )
                else:
                    self._reasoning_widget = Static(
                        f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(full)}[/dim]",
                        classes="reasoning-msg",
                    )
                    self._bench_log(
                        f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(full)}[/dim]"
                    )
                    self._mount_widget(self._reasoning_widget)
                self._scroll_output()
            return

        if etype == SessionEventType.ASSISTANT_REASONING:
            text = getattr(data, "reasoning_text", "") or ""
            if text and not self._reasoning_buf:
                self._mount_output(
                    f"[bold magenta]Thinking:[/bold magenta] [dim]{escape(text)}[/dim]",
                    "reasoning-msg",
                )
            return

        # --- Tool execution start ---
        if etype == SessionEventType.TOOL_EXECUTION_START:
            tool_name = getattr(data, "tool_name", "?") or "?"
            call_id = getattr(data, "tool_call_id", None)
            if call_id:
                self._tool_names[call_id] = tool_name
            args = getattr(data, "arguments", None)

            # report_intent: display as bold intent title, skip tool chrome
            if tool_name == "report_intent":
                args_dict = self._parse_tool_args(args)
                intent = args_dict.get("intent", "")
                if intent:
                    self._mount_output(
                        f"\n[bold]{escape(intent)}[/bold]",
                        "meta-msg",
                    )
                return

            # Store write_file content for display in the result handler
            if tool_name == "write_file":
                args_dict = self._parse_tool_args(args)
                content = args_dict.get("content", "")
                if call_id and content:
                    self._pending_writes[call_id] = content

            # Store edit args for display in the result handler
            if tool_name == "edit":
                args_dict = self._parse_tool_args(args)
                if call_id:
                    self._pending_edits[call_id] = {
                        "old_str": args_dict.get("old_str", ""),
                        "new_str": args_dict.get("new_str", ""),
                    }

            label = self._format_tool_start(tool_name, args)
            self._mount_output(label, "tool-msg")

            # Reset live output state for command tools
            if tool_name in self._LIVE_OUTPUT_TOOLS:
                self._live_output_lines = []
                self._live_output_widget = None

            return

        # --- Tool execution complete ---
        if etype == SessionEventType.TOOL_EXECUTION_COMPLETE:
            call_id = getattr(data, "tool_call_id", None)
            tool_name = getattr(data, "tool_name", None)
            if not tool_name and call_id:
                tool_name = self._tool_names.get(call_id)
            tool_name = tool_name or "tool"

            # report_intent: silently consume the result
            if tool_name in ("report_intent", "sql"):
                return

            # read_file: silently consume (no display needed)
            if tool_name == "read_file":
                return

            # Stop live output updates for command tools
            if tool_name in self._LIVE_OUTPUT_TOOLS:
                self._live_output_widget = None

            result = getattr(data, "result", None)
            result_text = ""
            if result:
                content = getattr(result, "content", None)
                if content:
                    result_text = str(content)

            # For write_file, attach the written content for display
            written_content = ""
            if tool_name == "write_file" and call_id:
                written_content = self._pending_writes.pop(call_id, "")

            # For edit, attach the old/new strings for display
            edit_info: dict[str, str] = {}
            if tool_name == "edit" and call_id:
                edit_info = self._pending_edits.pop(call_id, {})

            label = self._format_tool_result(
                tool_name,
                result_text,
                written_content=written_content,
                edit_info=edit_info,
            )
            self._mount_output(label, "tool-result-msg")
            return

        # --- Tool execution progress ---
        if etype == SessionEventType.TOOL_EXECUTION_PROGRESS:
            tool_name = getattr(data, "tool_name", "?") or "?"
            progress = getattr(data, "progress_message", "") or ""
            if progress:
                self._mount_output(
                    f"[dim]⚙ {escape(tool_name)}: {escape(progress)}[/dim]",
                    "tool-msg",
                )
            return

        # --- Session errors ---
        if etype == SessionEventType.SESSION_ERROR:
            msg = getattr(data, "message", "") or "Unknown error"
            err_type = getattr(data, "error_type", "") or ""
            label = f"[bold red]✘ Error:[/bold red] {escape(msg)}"
            if err_type:
                label += f" [dim]({escape(err_type)})[/dim]"
            self._mount_output(label, "error-msg")
            return

        # --- Session warnings / info ---
        if etype == SessionEventType.SESSION_WARNING:
            msg = getattr(data, "message", "") or str(data)
            self._mount_output(
                f"[bold yellow]⚠ Warning:[/bold yellow] {escape(msg)}",
                "session-msg",
            )
            return

        if etype == SessionEventType.SESSION_INFO:
            msg = getattr(data, "message", "") or str(data)
            self._mount_output(
                f"[dim]ℹ {escape(msg)}[/dim]",
                "session-msg",
            )
            return

        # --- Compaction ---
        if etype == SessionEventType.SESSION_COMPACTION_START:
            self._mount_output(
                "[dim]⟳ Context compaction starting…[/dim]",
                "meta-msg",
            )
            return

        if etype == SessionEventType.SESSION_COMPACTION_COMPLETE:
            pre = getattr(data, "pre_compaction_tokens", "?")
            post = getattr(data, "post_compaction_tokens", "?")
            self._mount_output(
                f"[dim]⟳ Context compacted: {pre} → {post} tokens[/dim]",
                "meta-msg",
            )
            return

        # --- Assistant message delta (streaming reply) ---
        if etype == SessionEventType.ASSISTANT_MESSAGE_DELTA:
            delta = getattr(data, "delta_content", "") or ""
            if not delta:
                return
            if not self._got_first_token:
                self._got_first_token = True
                # Start a fresh widget for assistant reply text
                self._streaming_widget = Static(
                    f"\n[bold green]Agent:[/bold green] {escape(delta)}",
                    classes="assistant-msg",
                )
                self._response_buf = [delta]
                container = self._container
                streaming_widget = self._streaming_widget
                if container and streaming_widget:

                    async def _do_mount_msg() -> None:
                        await container.mount(streaming_widget)
                        container.scroll_end(animate=False)

                    self.call_later(_do_mount_msg)
                return
            self._response_buf.append(delta)
            full = "".join(self._response_buf)
            if self._streaming_widget:
                self._streaming_widget.update(f"\n[bold green]Agent:[/bold green] {escape(full)}")
            self._scroll_output()
            return

        # --- Intent ---
        # Suppressed: report_intent tool already displays bold intent titles.
        if etype == SessionEventType.ASSISTANT_INTENT:
            return

        # --- Subagent events ---
        if etype == SessionEventType.SUBAGENT_STARTED:
            name = getattr(data, "agent_name", "") or getattr(data, "agent_display_name", "?")
            self._mount_output(
                f"[bold blue]▸ Subagent started:[/bold blue] {escape(str(name))}",
                "session-msg",
            )
            return

        if etype == SessionEventType.SUBAGENT_COMPLETED:
            name = getattr(data, "agent_name", "") or getattr(data, "agent_display_name", "?")
            self._mount_output(
                f"[bold blue]▸ Subagent completed:[/bold blue] {escape(str(name))}",
                "session-msg",
            )
            return

        if etype == SessionEventType.SUBAGENT_FAILED:
            name = getattr(data, "agent_name", "") or getattr(data, "agent_display_name", "?")
            self._mount_output(
                f"[bold red]▸ Subagent failed:[/bold red] {escape(str(name))}",
                "error-msg",
            )
            return

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_select_all(self) -> None:
        """Select all text in the TextArea."""
        ta = self.query_one("#input-area", TextArea)
        if not ta.disabled and ta.has_focus:
            ta.select_all()

    def action_run_benchmark(self) -> None:
        """Trigger benchmark run via keyboard shortcut."""
        if self._benchmark_active:
            self._request_followup_send()
        else:
            self._request_benchmark_start()

    def action_new_benchmark(self) -> None:
        """Reset the UI for a new benchmark."""
        if self._benchmark_active:
            self._request_benchmark_end()
            return
        self.query_one("#bench-name", Input).value = ""
        self.query_one("#input-area", TextArea).clear()
        self.query_one("#followup-input", Input).value = ""
        self._session = None
        self._update_run_button_state()

    async def action_quit(self) -> None:
        _log({"event": "benchmark_tui_quit"}, source="benchmark")
        if self._client:
            try:
                await self._client.stop()
            except Exception:
                pass
        self.exit()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    BenchmarkApp().run()


if __name__ == "__main__":
    main()
