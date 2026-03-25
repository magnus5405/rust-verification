"""Reports TUI — generate benchmark comparison plots from saved results."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Checkbox, Footer, Header, Input, Label, RichLog, Static

from src.benchmark.workspace import BENCHMARKS_ROOT


def _discover_batch_dirs() -> list[Path]:
    if not BENCHMARKS_ROOT.is_dir():
        return []
    return sorted({p.parent for p in BENCHMARKS_ROOT.rglob("aggregate.json")})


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
                        "Use entire benchmarks/ tree (recommended)",
                        id="use-all",
                        value=True,
                    )

            with VerticalScroll(id="batch-scroll"):
                self._batch_paths.clear()
                batches = _discover_batch_dirs()
                if not batches:
                    yield Static("[dim]No aggregate.json found under benchmarks/.[/dim]")
                for i, p in enumerate(batches[:500]):
                    try:
                        rel = str(p.relative_to(BENCHMARKS_ROOT))
                    except ValueError:
                        rel = str(p)
                    cid = f"batch-{i}"
                    self._batch_paths[cid] = p
                    yield Checkbox(rel, id=cid, value=False)
                if len(batches) > 500:
                    yield Static(f"[dim]… {len(batches) - 500} more not shown[/dim]")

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
                    yield Button("Generate report", variant="primary", id="generate")

            yield RichLog(id="log-panel", highlight=True, markup=True)
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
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
        )
        log.write(escape(f"Generating report → {output_dir} …"))
        res = generate_report(cfg)
        for w in res.warnings:
            log.write(escape(f"Warning: {w}"))
        for p in sorted(set(res.output_paths), key=lambda x: str(x)):
            log.write(escape(str(p)))
        if res.ok:
            log.write("[green]Done.[/green]")
        else:
            log.write("[red]No cells loaded; see warnings above.[/red]")
