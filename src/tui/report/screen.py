# mypy: disable-error-code="attr-defined,arg-type,misc,assignment,no-any-return"
"""Reports TUI split into discovery, controls, and generation services."""

from __future__ import annotations

import asyncio
from pathlib import Path

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Checkbox, Footer, Header, Input, Label, Static
from textual.worker import Worker, WorkerFailed

from src.benchmark.reporting.report import ReportResult
from src.benchmark.workspace import BENCHMARKS_ROOT
from src.tui.common.boot_overlay import BootOverlay
from src.tui.common.navigation import close_or_return_home
from src.tui.report import actions
from src.tui.report.services.batch_discovery import discover_batch_dirs
from src.tui.report.services.report_runner import (
    build_report_config,
    normalize_output_dir,
    run_report,
)
from src.tui.report.state import ReportScreenState
from src.tui.report.widgets.batch_selector import BatchSelector
from src.tui.report.widgets.generate_button import GenerateButton
from src.tui.report.widgets.generation_log import GenerationLog
from src.tui.report.widgets.loading_overview import LoadingOverview
from src.tui.report.widgets.model_filter_input import ModelFilterInput
from src.tui.report.widgets.output_dir_input import OutputDirInput
from src.tui.report.widgets.task_filter_input import TaskFilterInput

_GENERATE_LABEL = "Generate report"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_REPORT_BINDINGS = [
    Binding("q", "quit", "Menu", priority=True),
    Binding("q", "quit", "Menu"),
    Binding("ctrl+enter", "generate_report", "Generate report", priority=True),
]


def iter_report_result_messages(result: ReportResult) -> list[str]:
    messages: list[str] = []
    for warning in result.warnings:
        messages.append(f"Warning: {warning}")
    for output_path in sorted(set(result.output_paths), key=lambda item: str(item)):
        messages.append(str(output_path))
    messages.append("Done." if result.ok else "No cells loaded; see warnings above.")
    return messages


def format_batch_label(batch: Path, benchmarks_root: Path) -> str:
    try:
        return str(batch.relative_to(benchmarks_root))
    except ValueError:
        return str(batch)


class ReportView:
    """Select benchmark result folders and generate comparison reports."""

    TITLE = "Benchmark Reports"
    BINDINGS = _REPORT_BINDINGS

    CSS = """
    #report-body {
        width: 1fr;
        height: 1fr;
        padding: 1 2;
    }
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
    """

    def __init__(self) -> None:
        super().__init__()
        self.state = ReportScreenState()
        self.benchmarks_root = BENCHMARKS_ROOT

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="report-body"):
            with Horizontal(id="header-row"):
                with LoadingOverview(id="header-text-col"):
                    pass
                with Vertical(id="use-all-wrap"):
                    yield Checkbox("Use entire benchmarks/ tree", id="use-all", value=True)
            with BatchSelector():
                yield Static("[dim]Scanning benchmarks/…[/dim]", id="batch-placeholder")
            with Horizontal(id="form-band"):
                with Vertical(id="form-fields"):
                    with Horizontal(classes="form-row"):
                        yield Label("Output dir:", classes="form-label")
                        yield OutputDirInput(str(_REPO_ROOT / "reports" / "model-comparison"))
                    with Horizontal(classes="form-row"):
                        yield Label("Tasks (optional):", classes="form-label")
                        yield TaskFilterInput()
                    with Horizontal(classes="form-row form-row-last"):
                        yield Label("Models (optional):", classes="form-label")
                        yield ModelFilterInput()
                with Vertical(id="generate-wrap"):
                    yield GenerateButton()
            yield GenerationLog()
        yield Footer()
        yield BootOverlay("Scanning benchmarks/…")

    async def on_mount(self) -> None:
        worker = self.run_worker(
            discover_batch_dirs,
            thread=True,
            exclusive=True,
            group="discover",
            exit_on_error=False,
            name="discover_batches",
        )
        asyncio.create_task(self._apply_discovery_results(worker))

    def _hide_boot_overlay(self) -> None:
        self.query_one("#boot-overlay", BootOverlay).hide()

    def _generation_log(self) -> GenerationLog:
        return self.query_one("#log-panel", GenerationLog)

    def _report_progress(self, message: str) -> None:
        self._generation_log().append_from_thread(message)

    def _sync_batch_checkbox_enabled(self) -> None:
        use_all = self.query_one("#use-all", Checkbox).value
        scroll = self.query_one("#batch-scroll", BatchSelector)
        scroll.set_class(use_all, "batch-pick-disabled")
        for checkbox in self.query(Checkbox):
            checkbox_id = checkbox.id or ""
            if checkbox_id.startswith("batch-"):
                checkbox.disabled = use_all

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if event.checkbox.id == "use-all":
            self._sync_batch_checkbox_enabled()

    async def _apply_discovery_results(self, worker: Worker[list[Path]]) -> None:
        scroll = self.query_one("#batch-scroll", BatchSelector)
        placeholder = self.query_one("#batch-placeholder", Static)
        generate_button = self.query_one("#generate", GenerateButton)

        try:
            batches = await worker.wait()
        except WorkerFailed as exc:
            await placeholder.remove()
            await scroll.mount(
                Static(f"[red]Could not scan benchmarks/: {escape(str(exc.error))}[/red]")
            )
            self._hide_boot_overlay()
            generate_button.disabled = False
            return

        self.state.batch_paths.clear()
        await placeholder.remove()

        if not batches:
            await scroll.mount(Static("[dim]No aggregate.json found under benchmarks/.[/dim]"))
        else:
            for index, batch in enumerate(batches[:500]):
                relative = format_batch_label(batch, self.benchmarks_root)
                checkbox_id = f"batch-{index}"
                self.state.batch_paths[checkbox_id] = batch
                await scroll.mount(Checkbox(relative, id=checkbox_id, value=False))
            if len(batches) > 500:
                await scroll.mount(Static(f"[dim]… {len(batches) - 500} more not shown[/dim]"))

        self.state.discovering = False
        self._hide_boot_overlay()
        generate_button.disabled = False
        self._sync_batch_checkbox_enabled()

    async def _request_generate_report(self) -> None:
        log = self._generation_log()
        log.clear()
        selected_inputs = actions.selected_input_paths(self)
        if not selected_inputs:
            log.append_line('Select at least one batch folder or enable "entire tree".')
            return

        output_dir = normalize_output_dir(
            self.query_one("#output-dir", Input).value,
            _REPO_ROOT,
        )
        report_config = build_report_config(
            inputs=selected_inputs,
            output_dir=output_dir,
            task_filters=actions.parse_filters(self.query_one("#tasks-filter", Input).value),
            model_filters=actions.parse_filters(self.query_one("#models-filter", Input).value),
            progress=self._report_progress,
        )

        button = self.query_one("#generate", GenerateButton)
        button.disabled = True
        button.label = "Generating..."
        self.state.generating = True
        log.append_line(f"Generating report -> {output_dir} ...")
        try:
            worker = self.run_worker(
                lambda: run_report(report_config),
                thread=True,
                exclusive=True,
                group="report",
                exit_on_error=False,
                name="generate_report",
            )
            result = await worker.wait()
        except WorkerFailed as exc:
            log.append_line(f"Report failed: {exc.error}")
        else:
            for message in iter_report_result_messages(result):
                log.append_line(message)
        finally:
            self.state.generating = False
            button.disabled = False
            button.label = _GENERATE_LABEL

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "generate":
            await self._request_generate_report()

    async def action_generate_report(self) -> None:
        if self.state.generating:
            return
        await self._request_generate_report()

    async def action_quit(self) -> None:
        await close_or_return_home(self)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "generate_report":
            try:
                generate_disabled = self.query_one("#generate", GenerateButton).disabled
            except Exception:
                generate_disabled = True
            return not self.state.generating and not generate_disabled
        return True


class ReportScreen(ReportView, Screen[None]):
    """Launcher-hosted reports TUI screen."""

    CSS = ReportView.CSS
    BINDINGS = _REPORT_BINDINGS


class ReportApp(ReportView, App[None]):
    """Standalone reports TUI app."""

    CSS = ReportView.CSS
    BINDINGS = _REPORT_BINDINGS
