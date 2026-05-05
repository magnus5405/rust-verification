"""Shared model abstractions used by the benchmark runner."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.models.model_interface import SDKClient, ToolFactoryInterface

__all__ = ["SDKClient", "ToolFactoryInterface"]


def __getattr__(name: str) -> object:
    if name in {"SDKClient", "ToolFactoryInterface"}:
        from src.models import model_interface

        return getattr(model_interface, name)
    raise AttributeError(name)
