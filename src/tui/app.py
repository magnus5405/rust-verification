"""Root landing menu for the Textual UI package."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Button, Footer, Header, Static

from src.tui.routes import ROUTE_BENCHMARK, ROUTE_CONFIG, ROUTE_REPORT


class RootTuiApp(App[str | None]):
    """Simple landing screen that routes into the maintained TUIs."""

    TITLE = "Rust Verification"
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("b", "open_benchmark", "Benchmark"),
        Binding("r", "open_report", "Reports"),
        Binding("c", "open_config", "Config"),
    ]

    CSS = """
    Screen {
        align: center middle;
    }
    #home {
        width: 72;
        max-width: 100%;
        height: auto;
        padding: 1 2;
        border: round $primary;
        background: $panel;
    }
    #title {
        margin-bottom: 1;
    }
    #subtitle {
        color: $text-muted;
        margin-bottom: 1;
    }
    .home-button {
        width: 1fr;
        margin-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="home"):
            yield Static("[b]Rust Verification Benchmark Framework[/b]", id="title")
            yield Static(
                "Generating, translating, and validating Rust code using AI agents to "
                "generate formal verifications, specifications, and proofs.",
                id="subtitle",
            )
            yield Button("Benchmark Runner", id="open-benchmark", classes="home-button")
            yield Button("Reports", id="open-report", classes="home-button")
            yield Button("Configuration", id="open-config", classes="home-button")
            yield Button("Quit", id="exit-app", classes="home-button")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-benchmark":
            self.exit(ROUTE_BENCHMARK)
            return
        if event.button.id == "open-report":
            self.exit(ROUTE_REPORT)
            return
        if event.button.id == "open-config":
            self.exit(ROUTE_CONFIG)
            return
        self.exit(None)

    def action_open_benchmark(self) -> None:
        self.exit(ROUTE_BENCHMARK)

    def action_open_config(self) -> None:
        self.exit(ROUTE_CONFIG)

    def action_open_report(self) -> None:
        self.exit(ROUTE_REPORT)


LauncherApp = RootTuiApp
