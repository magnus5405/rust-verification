"""Configuration TUI package."""

from __future__ import annotations

__all__ = ["SDKConfiguration"]


def __getattr__(name: str):
    if name == "SDKConfiguration":
        from src.tui.config.screen import SDKConfiguration

        return SDKConfiguration
    raise AttributeError(name)
