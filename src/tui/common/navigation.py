"""Helpers for closing standalone or launcher-hosted TUI views."""

from __future__ import annotations

import inspect
from typing import Any


async def close_or_return_home(node: Any) -> None:
    """Close a TUI node, returning to the launcher home screen when hosted there."""
    app = node.app
    return_home = getattr(app, "return_home_from_child", None)
    if callable(return_home):
        result = return_home()
        if inspect.isawaitable(result):
            await result
        return

    exit_app = getattr(node, "exit", None)
    if callable(exit_app):
        exit_app()
        return

    app.exit()
