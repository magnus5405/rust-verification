"""Benchmark TUI — interactive Textual app for running benchmarks.

Supports three input modes:
  1. **Rust Code** — user pastes Rust code, AI builds/tests/verifies it.
  2. **Natural Language** — user describes the problem, AI generates + verifies.
  3. **Verina Benchmark** — user picks a pre-existing Lean 4 benchmark.

The AI drives the pipeline via custom Copilot SDK tools (cargo build, cargo
test, cargo hax into lean, lake build, read/write file) and reacts to errors.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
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

from src.copilot import CopilotClient
from src.copilot.log import log_to_file as _log

from src.benchmarks.tools import create_benchmark_tools
from src.benchmarks.verina_loader import VerinaLoader
from src.benchmarks.workspace import BenchmarkWorkspace

# Copilot model config written by the config TUI.
_COPILOT_CFG_PATH = Path(__file__).resolve().parent.parent / "copilot" / "config.yaml"


def _load_copilot_config() -> dict:
    if _COPILOT_CFG_PATH.exists():
        with open(_COPILOT_CFG_PATH) as f:
            return yaml.safe_load(f) or {}
    return {}


# ---------------------------------------------------------------------------
# System prompts
# ---------------------------------------------------------------------------

_RUST_CODE_PROMPT = """\
You are an expert Rust developer and formal-verification engineer.
The user has provided Rust source code in `src/lib.rs` inside the benchmark workspace.

Your task — execute each step, reacting to errors (retry up to {max_retries} times per step):

1. Read the code with `read_file` path="src/lib.rs".
2. Run `cargo_build`. If it fails, read the errors, fix the code with `write_file`, and retry.
3. Write comprehensive unit tests to `tests/test_main.rs` (a `#[cfg(test)] mod tests` block).
   Then run `cargo_test`. If tests fail, fix code or tests and retry.
4. Add hax macro annotations (`#[hax_lib::requires(...)]`, `#[hax_lib::ensures(...)]`, etc.)
   to `src/lib.rs` for formal verification.
5. Run `cargo_hax_into_lean` to translate the annotated Rust into Lean 4 proofs.
   If it fails, adjust annotations and retry.
6. Run `lake_build` (lean_dir="proofs") to verify the generated Lean proofs.
   If it fails, read errors, adjust, and retry.
7. Summarise the final status: which steps passed and which failed.

Important: always use `write_file` and `read_file` to interact with workspace files.
Never output raw code in your message — write it to files via tools.
"""

_NATURAL_LANGUAGE_PROMPT = """\
You are an expert Rust developer and formal-verification engineer.
The user has provided a natural-language description of the desired program.

Your task — execute each step, reacting to errors (retry up to {max_retries} times per step):

1. Generate correct, idiomatic, safe Rust code that solves the problem.
   Write it to `src/lib.rs` using `write_file`.
2. Run `cargo_build`. If it fails, read error output, fix the code, and retry.
3. Write comprehensive unit tests to `tests/test_main.rs`.
   Run `cargo_test`. If tests fail, fix and retry.
4. Add hax macro annotations for formal verification to `src/lib.rs`.
5. Run `cargo_hax_into_lean`. Fix errors and retry if needed.
6. Run `lake_build` (lean_dir="proofs") to verify proofs. Fix and retry if needed.
7. Summarise the final status.

Important: always use `write_file` and `read_file` — never output raw code in your message.
"""

_VERINA_PROMPT = """\
You are an expert Lean 4 developer.
A Lean 4 verification benchmark has been loaded into the workspace.

The file `proofs/lean_code.lean` contains a skeleton with `-- !benchmark @start code`
and `-- !benchmark @end code` markers. Your job is to fill in ONLY the code section
between those markers to implement the function correctly.

Context provided:
- Description: {description}
- Function signature: {signature}
- Test cases are in `tests/tests.json` for reference.

Steps (retry up to {max_retries} times):
1. Read `proofs/lean_code.lean` with `read_file`.
2. Understand the skeleton: identify the `-- !benchmark @start code` and
   `-- !benchmark @end code` markers.
3. Write your implementation BETWEEN those markers. Preserve ALL existing markers
   and code outside the markers. Use `write_file` to save the updated file.
4. Run `lake_build` (lean_dir="proofs") to verify. If it fails, read errors,
   adjust your implementation, and retry.
5. Summarise the result.

Important: do NOT delete or move any `-- !benchmark` markers.
"""


_PIPELINE_STEPS: dict[str, list[str]] = {
    "rust_code": [
        "Read the provided Rust source.",
        "Build with cargo and fix compile errors.",
        "Create and run comprehensive unit tests.",
        "Add hax pre/post-condition annotations.",
        "Translate Rust+hax to Lean with cargo hax.",
        "Build Lean proofs with lake.",
        "Summarise pass/fail status.",
    ],
    "natural_language": [
        "Generate Rust code from the problem description.",
        "Build with cargo and fix compile errors.",
        "Create and run comprehensive unit tests.",
        "Add hax pre/post-condition annotations.",
        "Translate Rust+hax to Lean with cargo hax.",
        "Build Lean proofs with lake.",
        "Summarise pass/fail status.",
    ],
    "verina": [
        "Read the Lean skeleton.",
        "Identify benchmark code markers.",
        "Implement code between the markers.",
        "Verify with lake build.",
        "Summarise pass/fail status.",
    ],
}

_PROMPT_BRIEFS: dict[str, str] = {
    "rust_code": "Validate the provided Rust code via build, tests, hax translation, and Lean proof checks.",
    "natural_language": "Generate Rust from the description, then build, test, annotate, and verify Lean proofs.",
    "verina": "Fill the Lean benchmark code section (between markers) and verify with lake build.",
}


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
        height: auto;
        padding: 1 1;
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
    #verina-select {
        width: 24;
        margin: 0 1;
        display: none;
    }
    #verina-select.show {
        display: block;
    }
    #input-area {
        height: 10;
        margin: 0 2;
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
        margin-left: 1;
    }
    #output-container {
        height: 1fr;
        padding: 0 2;
    }
    .user-msg {
        margin: 1 0 0 0;
    }
    .assistant-msg {
        margin: 0 0 0 0;
    }
    .tool-msg {
        margin: 0 0 0 2;
    }
    .meta-msg {
        margin: 0 0 1 0;
        color: $text-muted;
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
        self._dot_timer = None
        self._dot_count = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._t0 = 0.0
        self._step_widget: Static | None = None
        self._step_mode: str | None = None
        self._step_index = 0
        self._workspace_mgr = BenchmarkWorkspace()
        self._verina_loader = VerinaLoader()
        self._verina_ids: list[str] = []
        self._input_mode = "rust_code"

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header()

        yield Static("Starting…", id="status-bar")

        with Horizontal(id="config-row"):
            yield Input(
                placeholder="benchmark-name",
                id="bench-name",
            )
            with RadioSet(id="mode-radio"):
                yield RadioButton("Rust Code", value=True, id="rb-rust")
                yield RadioButton("Natural Language", id="rb-nl")
                yield RadioButton("Verina", id="rb-verina")
            yield Select(
                [],
                prompt="Select verina benchmark…",
                id="verina-select",
                disabled=True,
            )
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
                "[dim]Configure a benchmark name, select mode, and press Run.[/dim]",
                id="welcome-msg",
            )

        yield Footer()

    # ------------------------------------------------------------------
    # Boot
    # ------------------------------------------------------------------

    async def on_mount(self) -> None:
        self._boot()

    @work(exclusive=True, group="boot")
    async def _boot(self) -> None:
        status = self.query_one("#status-bar", Static)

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

        # Start SDK - CopilotClient reads token from environment and validates auth
        try:
            self._client = CopilotClient()
            await self._client.start()
        except Exception as exc:
            status.update(f"[red]✘ Failed to start Copilot: {escape(str(exc))}[/red]")
            return

        # Get GitHub username for display
        user = self._fetch_github_user(token) or "token"
        _log({"event": "benchmark_tui_authenticated", "user": user}, source="benchmark")

        # Load model config from copilot/config.yaml
        copilot_cfg = _load_copilot_config()
        self._model_id = copilot_cfg.get("model")
        self._reasoning = copilot_cfg.get("reasoning_effort")

        model_label = self._model_id or "default"
        status.update(
            f"[green]✔[/green] Authenticated as [b]{escape(user)}[/b]  "
            f"· model: [b]{escape(model_label)}[/b]"
        )

        # Load verina benchmarks
        self._verina_ids = self._verina_loader.list_ids()
        sel = self.query_one("#verina-select", Select)
        sel.set_options([(vid, vid) for vid in self._verina_ids])
        self._update_run_button_state()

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
                return json.loads(resp.read()).get("login")
        except Exception:
            return None

    def _get_benchmark_name(self) -> str:
        """Return the trimmed benchmark name from the input field."""
        return self.query_one("#bench-name", Input).value.strip()

    def _update_run_button_state(self) -> None:
        """Keep the run button in sync with app busy state."""
        run_button = self.query_one("#run-btn", Button)
        run_button.disabled = self._busy

    def _request_benchmark_start(self) -> None:
        """Validate required fields before launching a benchmark run."""
        if self._busy:
            self.notify("A benchmark is still running.", severity="warning")
            return

        if not self._get_benchmark_name():
            self.notify("Enter a benchmark name.", severity="warning")
            self._update_run_button_state()
            return

        self._start_benchmark()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        btn_id = event.pressed.id
        sel = self.query_one("#verina-select", Select)
        ta = self.query_one("#input-area", TextArea)

        if btn_id == "rb-rust":
            self._input_mode = "rust_code"
            sel.remove_class("show")
            sel.disabled = True
            ta.remove_class("hidden")
            ta.disabled = False
            ta.language = "rust"
        elif btn_id == "rb-nl":
            self._input_mode = "natural_language"
            sel.remove_class("show")
            sel.disabled = True
            ta.remove_class("hidden")
            ta.disabled = False
            ta.language = "markdown"
        elif btn_id == "rb-verina":
            self._input_mode = "verina"
            sel.add_class("show")
            sel.disabled = False
            ta.add_class("hidden")
            ta.disabled = True

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run-btn":
            self._request_benchmark_start()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Enable/disable run button based on benchmark name."""
        if event.input.id == "bench-name":
            self._update_run_button_state()

    def _set_run_buttons_disabled(self, disabled: bool) -> None:
        """Disable/enable all benchmark controls (used during benchmark execution)."""
        self.query_one("#bench-name", Input).disabled = disabled
        self.query_one("#mode-radio", RadioSet).disabled = disabled
        self.query_one("#verina-select", Select).disabled = disabled or self._input_mode != "verina"
        ta = self.query_one("#input-area", TextArea)
        if disabled:
            ta.add_class("collapsed")
        else:
            ta.remove_class("collapsed")
        self._update_run_button_state()

    # ------------------------------------------------------------------
    # Benchmark entry point
    # ------------------------------------------------------------------

    @work(exclusive=True, group="benchmark")
    async def _start_benchmark(self) -> None:
        name = self.query_one("#bench-name", Input).value.strip()

        mode = self._input_mode
        container = self.query_one("#output-container", VerticalScroll)

        if mode == "verina":
            sel = self.query_one("#verina-select", Select)
            verina_id = sel.value
            if not isinstance(verina_id, str):
                self.notify("Select a verina benchmark.", severity="warning")
                return
            await self._do_benchmark_verina(name, verina_id, container)
        else:
            text = self.query_one("#input-area", TextArea).text.strip()
            if not text:
                self.notify("Enter Rust code or a description.", severity="warning")
                return
            await self._do_benchmark(name, text, mode, container)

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
        self._busy = True
        self._set_run_buttons_disabled(True)

        # Create workspace
        try:
            ws = self._workspace_mgr.create(name, input_type=mode, overwrite=True)
        except Exception as exc:
            await container.mount(
                Static(f"[red]Workspace error: {escape(str(exc))}[/red]", classes="user-msg")
            )
            self._busy = False
            self._set_run_buttons_disabled(False)
            return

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
        await container.mount(
            Static(f"[dim]Workspace: {ws}[/dim]", classes="meta-msg")
        )
        container.scroll_end(animate=False)

        await self._run_session(ws, system_prompt, user_prompt, mode, container)

        self._busy = False
        self._set_run_buttons_disabled(False)

    # ------------------------------------------------------------------
    # Verina benchmark
    # ------------------------------------------------------------------

    async def _do_benchmark_verina(
        self,
        name: str,
        verina_id: str,
        container: VerticalScroll,
    ) -> None:
        self._busy = True
        self._set_run_buttons_disabled(True)

        # Load verina entry
        try:
            entry = self._verina_loader.load(verina_id)
        except FileNotFoundError as exc:
            await container.mount(
                Static(f"[red]{escape(str(exc))}[/red]", classes="user-msg")
            )
            self._busy = False
            self._set_run_buttons_disabled(False)
            return

        # Create workspace and populate from verina
        try:
            ws = self._workspace_mgr.create(name, input_type="verina", overwrite=True)
            self._verina_loader.to_workspace(entry, ws)
        except Exception as exc:
            await container.mount(
                Static(f"[red]Workspace error: {escape(str(exc))}[/red]", classes="user-msg")
            )
            self._busy = False
            self._set_run_buttons_disabled(False)
            return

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

        await self._run_session(ws, system_prompt, user_prompt, "verina", container)

        self._busy = False
        self._set_run_buttons_disabled(False)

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
        tools = create_benchmark_tools(workspace)

        steps = _PIPELINE_STEPS.get(mode, ["Start benchmark.", "Summarise pass/fail status."])
        prompt_preview = " ".join(user_prompt.strip().split())
        prompt_preview = prompt_preview[:120] + ("…" if len(prompt_preview) > 120 else "")

        await container.mount(
            Static(
                f"[bold yellow]Prompt:[/bold yellow] {escape(_PROMPT_BRIEFS.get(mode, 'Run benchmark workflow.'))}",
                classes="meta-msg",
            )
        )
        await container.mount(
            Static(f"[dim]Prompt preview: {escape(prompt_preview)}[/dim]", classes="meta-msg")
        )

        self._step_mode = mode
        self._step_index = 1
        self._step_widget = Static(
            f"[bold yellow]Step {self._step_index}/{len(steps)}:[/bold yellow] {escape(steps[self._step_index - 1])}",
            classes="meta-msg",
        )
        await container.mount(self._step_widget)

        session_cfg: dict[str, Any] = {
            "model": self._model_id or "gpt-4.1",
            "streaming": True,
            "system_prompt": system_prompt,
            "tools": tools,
            "on_permission_request": PermissionHandler.approve_all,
        }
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
            return

        # Streaming state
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
        self._dot_timer = self.set_interval(0.4, self._animate_dots)
        self._t0 = time.monotonic()
        self._input_tokens = 0
        self._output_tokens = 0

        self._session.on(self._on_stream_event)

        try:
            await self._session.send_and_wait({"prompt": user_prompt})
        except Exception as exc:
            widget.update(
                f"[bold green]Agent:[/bold green] [red]{escape(str(exc))}[/red]"
            )
            _log({"event": "benchmark_error", "error": str(exc)}, source="benchmark")
        finally:
            elapsed = time.monotonic() - self._t0
            response_text = "".join(self._response_buf)
            _log({
                "event": "benchmark_session_done",
                "workspace": str(workspace),
                "model": self._model_id,
                "response_length": len(response_text),
                "input_tokens": self._input_tokens,
                "output_tokens": self._output_tokens,
                "elapsed_seconds": round(elapsed, 3),
            }, source="benchmark")

            if self._dot_timer:
                self._dot_timer.stop()
                self._dot_timer = None
            self._streaming_widget = None
            self._step_widget = None
            self._step_mode = None
            self._step_index = 0

            # Meta line
            meta_parts = [f"{elapsed:.1f}s"]
            if self._input_tokens or self._output_tokens:
                meta_parts.append(
                    f"{self._input_tokens:d} → {self._output_tokens:d} tokens"
                )
            await container.mount(
                Static(f"[dim]{' · '.join(meta_parts)}[/dim]", classes="meta-msg")
            )

            # Save results
            self._workspace_mgr.save_result(workspace, {
                "model": self._model_id,
                "elapsed_seconds": round(elapsed, 3),
                "input_tokens": self._input_tokens,
                "output_tokens": self._output_tokens,
                "response_length": len(response_text),
            })

            container.scroll_end(animate=False)

    def _set_step(self, step_index: int) -> None:
        if not self._step_widget or not self._step_mode:
            return
        steps = _PIPELINE_STEPS.get(self._step_mode, [])
        if not steps:
            return
        if step_index <= self._step_index or step_index > len(steps):
            return
        self._step_index = step_index
        self._step_widget.update(
            f"[bold yellow]Step {self._step_index}/{len(steps)}:[/bold yellow] "
            f"{escape(steps[self._step_index - 1])}"
        )

    def _step_from_tool_event(self, event: Any) -> int | None:
        if not self._step_mode:
            return None

        event_type = str(getattr(event, "type", "")).lower()
        data_repr = str(getattr(event, "data", "")).lower()
        haystack = f"{event_type} {data_repr}"
        if "tool" not in haystack:
            return None

        if "cargo_build" in haystack:
            return 2
        if "cargo_test" in haystack:
            return 3
        if "cargo_hax_into_lean" in haystack:
            return 5
        if "lake_build" in haystack:
            return 4 if self._step_mode == "verina" else 6
        if "read_file" in haystack:
            return 1
        if "write_file" in haystack:
            if self._step_mode == "natural_language":
                return 1
            if self._step_mode == "verina":
                return 3
            if self._step_mode == "rust_code":
                return 4 if self._step_index >= 3 else 2

        return None

    # ------------------------------------------------------------------
    # Streaming helpers
    # ------------------------------------------------------------------

    def _animate_dots(self) -> None:
        if self._got_first_token or not self._streaming_widget:
            return
        self._dot_count = (self._dot_count + 1) % 5
        n = self._dot_count + 1 if self._dot_count < 3 else 5 - self._dot_count
        self._streaming_widget.update(
            f"[bold green]Agent:[/bold green] [dim]{'.' * n}[/dim]"
        )

    def _on_stream_event(self, event: Any) -> None:
        if event.type == SessionEventType.ASSISTANT_USAGE:
            self._input_tokens += int(getattr(event.data, "input_tokens", 0))
            self._output_tokens += int(getattr(event.data, "output_tokens", 0))

        step = self._step_from_tool_event(event)
        if step:
            self._set_step(step)

        if (
            event.type == SessionEventType.ASSISTANT_MESSAGE_DELTA
            and self._streaming_widget
        ):
            if not self._got_first_token:
                self._got_first_token = True
                if self._step_mode:
                    self._set_step(len(_PIPELINE_STEPS.get(self._step_mode, [])))
                if self._dot_timer:
                    self._dot_timer.stop()
                    self._dot_timer = None
            self._response_buf.append(event.data.delta_content)
            full = "".join(self._response_buf)
            self._streaming_widget.update(
                f"[bold green]Agent:[/bold green] {escape(full)}"
            )
            try:
                self.query_one("#output-container", VerticalScroll).scroll_end(
                    animate=False
                )
            except Exception:
                pass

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
        self._request_benchmark_start()

    def action_new_benchmark(self) -> None:
        """Reset the UI for a new benchmark."""
        if self._busy:
            self.notify("A benchmark is still running.", severity="warning")
            return
        self.query_one("#bench-name", Input).value = ""
        self.query_one("#input-area", TextArea).clear()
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
