"""Root landing menu for the Textual UI package."""

from __future__ import annotations

import asyncio
from typing import Any, cast

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static

from src.tui.common.boot_overlay import BootOverlay
from src.tui.routes import ROUTE_BENCHMARK, ROUTE_CONFIG, ROUTE_REPORT


_ROUTE_LOADING_MESSAGES = {
    ROUTE_BENCHMARK: "Initializing benchmark runner...",
    ROUTE_REPORT: "Scanning benchmarks...",
    ROUTE_CONFIG: "Loading profiles...",
}

_HOME_CSS = """
HomeScreen {
    align: center middle;
}
HomeScreen #home {
    width: 72;
    max-width: 100%;
    height: auto;
    padding: 1 2;
    border: round $primary;
    background: $panel;
}
HomeScreen #title {
    margin-bottom: 1;
}
HomeScreen #subtitle {
    color: $text-muted;
    margin-bottom: 1;
}
HomeScreen .home-button {
    width: 1fr;
    margin-top: 1;
}
"""


class HomeScreen(Screen[None]):
    """Simple landing screen that routes into the maintained TUIs."""

    TITLE = "Rust Verification"
    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit"),
        Binding("b", "open_benchmark", "Benchmark"),
        Binding("r", "open_report", "Reports"),
        Binding("c", "open_config", "Config"),
    ]

    CSS = _HOME_CSS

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

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-benchmark":
            await self._open_route(ROUTE_BENCHMARK)
            return
        if event.button.id == "open-report":
            await self._open_route(ROUTE_REPORT)
            return
        if event.button.id == "open-config":
            await self._open_route(ROUTE_CONFIG)
            return
        self.app.exit()

    async def _open_route(self, route: str) -> None:
        overlay = BootOverlay(_ROUTE_LOADING_MESSAGES.get(route, "Loading..."))
        await self.mount(overlay)
        await asyncio.sleep(0)
        try:
            await cast(Any, self.app).open_route(route)
        finally:
            if overlay.is_mounted:
                await overlay.remove()

    async def action_open_benchmark(self) -> None:
        await self._open_route(ROUTE_BENCHMARK)

    async def action_open_config(self) -> None:
        await self._open_route(ROUTE_CONFIG)

    async def action_open_report(self) -> None:
        await self._open_route(ROUTE_REPORT)

    async def action_quit(self) -> None:
        self.app.exit()


class RootTuiApp(App[None]):
    """Launcher app that keeps the terminal session alive while routing."""

    TITLE = "Rust Verification"
    CSS = _HOME_CSS

    def get_default_screen(self) -> Screen[None]:
        return HomeScreen()

    async def open_route(self, route: str) -> None:
        if route == ROUTE_BENCHMARK:
            from src.tui.benchmark.screen import BenchmarkScreen

            self.title = "Benchmark Runner"
            await self.push_screen(BenchmarkScreen())
            return
        if route == ROUTE_REPORT:
            from src.tui.report.screen import ReportScreen

            self.title = "Benchmark Reports"
            await self.push_screen(ReportScreen())
            return
        if route == ROUTE_CONFIG:
            from src.tui.config.screen import SDKConfigurationScreen

            self.title = "Agent Configuration"
            await self.push_screen(SDKConfigurationScreen())
            return
        self.exit()

    async def return_home_from_child(self) -> None:
        self.title = self.TITLE
        if len(self.screen_stack) > 1:
            await self.pop_screen()
        else:
            self.exit()

    async def action_quit(self) -> None:
        if len(self.screen_stack) > 1:
            await self.return_home_from_child()
        else:
            self.exit()


LauncherApp = RootTuiApp
