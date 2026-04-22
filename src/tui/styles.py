"""Shared CSS fragments for TUI screens."""

BOOT_OVERLAY_CSS = """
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
