"""Load configuration settings for the Textual config screen."""
# mypy: ignore-errors


from __future__ import annotations

from src.tui.models import ResolvedAppConfig, TuiSettings
from src.tui.settings import flatten_settings, load_settings, resolve_runtime_settings


def load_screen_settings() -> tuple[TuiSettings, ResolvedAppConfig]:
    """Load persisted settings together with env-resolved runtime values."""

    persisted = load_settings()
    resolved = resolve_runtime_settings(persisted)
    return persisted, resolved


def load_flat_runtime_config() -> dict[str, object]:
    """Return backward-compatible flat config keys."""

    return flatten_settings(resolve_runtime_settings())
