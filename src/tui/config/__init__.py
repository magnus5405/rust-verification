"""Configuration TUI package."""

from __future__ import annotations

from typing import Any

__all__ = ["SDKConfiguration"]


def __getattr__(name: str) -> Any:
    if name == "SDKConfiguration":
        from src.tui.config.screen import SDKConfiguration

        return SDKConfiguration
    raise AttributeError(name)
