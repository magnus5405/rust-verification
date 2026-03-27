"""Reports TUI — generate benchmark comparison plots from saved results."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Checkbox, Footer, Header, Input, Label, LoadingIndicator, RichLog, Static
from textual.worker import Worker, WorkerFailed

from src.benchmark.discovery import discover_aggregate_batch_dirs
from src.benchmark.workspace import BENCHMARKS_ROOT

_GENERATE_LABEL = "Generate report"


def _discover_batch_dirs() -> list[Path]:
    return discover_aggregate_batch_dirs(BENCHMARKS_ROOT)


class ReportApp(App[None]):
    """Select benchmark result folders and generate comparison reports."""

    TITLE = "Benchmark Reports"
    BINDINGS = [
        Binding("q", "quit", "Quit"),
    ]

    CSS = """
    #report-body {
        width: 1fr;
        height: 1fr;
        padding: 1 2;
    }

    /* Row 1: equal halves — text | checkbox */
    #header-row {
        layout: horizontal;
        width: 1fr;
        height: auto;
        align: center middle;
    }
    #header-text-col {
        width: 1fr;
        height: auto;
    }
    #header-line-a {
        margin-bottom: 0;
    }
    #header-line-b {
        color: $text-muted;
        margin-top: 0;
    }
    #use-all-wrap {
        width: 1fr;
        height: auto;
        padding-left: 1;
        align: center middle;
    }

    #batch-scroll {
        height: 10;
        border: round $surface;
        padding: 0 1;
        margin-top: 1;
    }
    #batch-scroll.batch-pick-disabled {
        opacity: 0.45;
    }

    /* Output / tasks / models + Generate in one band */
    #form-band {
        layout: horizontal;
        width: 1fr;
        height: auto;
        align: center middle;
        margin-top: 1;
    }
    #form-fields {
        width: 1fr;
        height: auto;
    }
    /* Match row height to Input (typically 3 lines) so labels center vertically */
    .form-row {
        layout: horizontal;
        width: 1fr;
        height: 3;
        align: center middle;
        margin-bottom: 1;
    }
    .form-row-last {
        margin-bottom: 0;
    }
    .form-label {
        width: 28;
        min-width: 28;
        height: 3;
        content-align: right middle;
    }
    .form-input {
        width: 1fr;
        min-width: 20;
        height: 3;
    }
    #generate-wrap {
        width: auto;
        height: 100%;
        align: center middle;
        padding-left: 2;
    }
    #generate {
        min-width: 18;
    }

    #log-panel {
        height: 12;
        border: round $primary;
        margin-top: 1;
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
        self._batch_paths: dict[str, Path] = {}

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="report-body"):
            with Horizontal(id="header-row"):
                with Vertical(id="header-text-col"):
                    yield Static(
                        "[b]Comparison report[/b] — loads metrics.json / aggregate.json under benchmarks/.",
                        id="header-line-a",
                    )
                    yield Static(
                        "Or select batch folders (task/model directories with aggregate.json):",
                        id="header-line-b",
                    )
                with Vertical(id="use-all-wrap"):
                    yield Checkbox(
                        "Use entire benchmarks/ tree",
                        id="use-all",
                        value=True,
                    )

            with VerticalScroll(id="batch-scroll"):
                yield Static("[dim]Scanning benchmarks/…[/dim]", id="batch-placeholder")

            with Horizontal(id="form-band"):
                with Vertical(id="form-fields"):
                    with Horizontal(classes="form-row"):
                        yield Label("Output dir:", classes="form-label")
                        yield Input(
                            str(_REPO_ROOT / "reports" / "model-comparison"),
                            id="output-dir",
                            classes="form-input",
                        )
                    with Horizontal(classes="form-row"):
                        yield Label("Tasks (optional):", classes="form-label")
                        yield Input(
                            placeholder="e.g. division_for_loop,square (comma-separated list)",
                            id="tasks-filter",
                            classes="form-input",
                        )
                    with Horizontal(classes="form-row form-row-last"):
                        yield Label("Models (optional):", classes="form-label")
                        yield Input(
                            placeholder="filter substring or slug (comma-separated list)",
                            id="models-filter",
                            classes="form-input",
                        )
                with Vertical(id="generate-wrap"):
                    yield Button(_GENERATE_LABEL, variant="primary", id="generate", disabled=True)

            yield RichLog(id="log-panel", highlight=True, markup=True)
        yield Footer()
        with Container(id="boot-overlay"):
            with Vertical(id="boot-card"):
                yield LoadingIndicator()
                yield Label("Scanning benchmarks/…", id="boot-message")

    def _set_boot_message(self, message: str) -> None:
        try:
            self.query_one("#boot-message", Label).update(message)
        except Exception:
            return

    def _hide_boot_overlay(self) -> None:
        try:
            self.query_one("#boot-overlay", Container).display = False
        except Exception:
            return

    def _append_report_log_line(self, message: str) -> None:
        """Append one log line from the UI thread only."""
        try:
            self.query_one("#log-panel", RichLog).write(escape(message))
        except Exception:
            return

    def _report_progress(self, message: str) -> None:
        """Stream status from the report worker thread to the log (thread-safe)."""
        self.call_from_thread(self._append_report_log_line, message)

    def _sync_batch_checkbox_enabled(self) -> None:
        """When “entire tree” is on, batch folder checkboxes cannot be toggled."""
        try:
            use_all = self.query_one("#use-all", Checkbox).value
            scroll = self.query_one("#batch-scroll", VerticalScroll)
        except Exception:
            return
        scroll.set_class(use_all, "batch-pick-disabled")
        for cb in self.query(Checkbox):
            wid = cb.id or ""
            if wid.startswith("batch-"):
                cb.disabled = use_all

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if event.checkbox.id == "use-all":
            self._sync_batch_checkbox_enabled()

    async def on_mount(self) -> None:
        # Do not await discovery here: Textual may not paint until mount handlers finish,
        # so the loading overlay would never appear. Schedule the wait + UI updates instead.
        self._set_boot_message("Scanning benchmarks/…")
        worker = self.run_worker(
            _discover_batch_dirs,
            thread=True,
            exclusive=True,
            group="discover",
            exit_on_error=False,
            name="discover_batches",
        )
        asyncio.create_task(self._apply_discovery_results(worker))

    async def _apply_discovery_results(self, worker: Worker[list[Path]]) -> None:
        scroll = self.query_one("#batch-scroll", VerticalScroll)
        placeholder = self.query_one("#batch-placeholder", Static)
        gen_btn = self.query_one("#generate", Button)

        try:
            batches = await worker.wait()
        except WorkerFailed as exc:
            await placeholder.remove()
            await scroll.mount(
                Static(f"[red]Could not scan benchmarks/: {escape(str(exc.error))}[/red]")
            )
            self._hide_boot_overlay()
            gen_btn.disabled = False
            return

        self._batch_paths.clear()
        await placeholder.remove()

        if not batches:
            await scroll.mount(Static("[dim]No aggregate.json found under benchmarks/.[/dim]"))
        else:
            for i, p in enumerate(batches[:500]):
                try:
                    rel = str(p.relative_to(BENCHMARKS_ROOT))
                except ValueError:
                    rel = str(p)
                cid = f"batch-{i}"
                self._batch_paths[cid] = p
                await scroll.mount(Checkbox(rel, id=cid, value=False))
            if len(batches) > 500:
                await scroll.mount(
                    Static(f"[dim]… {len(batches) - 500} more not shown[/dim]")
                )

        self._hide_boot_overlay()
        gen_btn.disabled = False
        self._sync_batch_checkbox_enabled()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "generate":
            return
        log = self.query_one("#log-panel", RichLog)
        log.clear()

        try:
            from src.benchmark.reporting.report import ReportConfig, generate_report
        except ImportError as exc:
            log.write(escape(f"Import error (install matplotlib, pandas, numpy): {exc}"))
            return

        out_raw = self.query_one("#output-dir", Input).value.strip()
        output_dir = Path(out_raw)
        if not output_dir.is_absolute():
            output_dir = _REPO_ROOT / output_dir

        use_all = self.query_one("#use-all", Checkbox).value
        if use_all:
            inputs = [BENCHMARKS_ROOT]
        else:
            inputs = []
            for cb in self.query(Checkbox):
                wid = cb.id or ""
                if wid == "use-all" or wid not in self._batch_paths:
                    continue
                if cb.value:
                    inputs.append(self._batch_paths[wid])
            if not inputs:
                log.write(
                    "[yellow]Select at least one batch folder or enable “entire tree”.[/yellow]"
                )
                return

        tasks_raw = self.query_one("#tasks-filter", Input).value.strip()
        models_raw = self.query_one("#models-filter", Input).value.strip()
        task_filters = [t.strip() for t in tasks_raw.split(",") if t.strip()] or None
        model_filters = [m.strip() for m in models_raw.split(",") if m.strip()] or None

        cfg = ReportConfig(
            input_paths=inputs,
            output_dir=output_dir,
            task_filters=task_filters,
            model_filters=model_filters,
            formats="png",
            progress=self._report_progress,
        )
        log.write(escape(f"Generating report → {output_dir} …"))

        btn = self.query_one("#generate", Button)
        btn.disabled = True
        btn.label = "Generating..."
        try:
            report_worker = self.run_worker(
                lambda: generate_report(cfg),
                thread=True,
                exclusive=True,
                group="report",
                exit_on_error=False,
                name="generate_report",
            )
            res = await report_worker.wait()
        except WorkerFailed as exc:
            log.write(escape(f"Report failed: {exc.error}"))
        else:
            for w in res.warnings:
                log.write(escape(f"Warning: {w}"))
            for p in sorted(set(res.output_paths), key=lambda x: str(x)):
                log.write(escape(str(p)))
            if res.ok:
                log.write("[green]Done.[/green]")
            else:
                log.write("[red]No cells loaded; see warnings above.[/red]")
        finally:
            btn.disabled = False
            btn.label = _GENERATE_LABEL
