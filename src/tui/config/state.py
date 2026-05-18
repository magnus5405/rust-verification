"""State models for the configuration TUI."""
# mypy: ignore-errors


from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from textual.timer import Timer
from textual.widgets import Static

from src.models.model_interface import ModelSelectionOption
from src.tui.models import ResolvedAppConfig, TuiSettings


@dataclass
class ConfigScreenState:
    """Mutable UI state for the configuration screen."""

    persisted_settings: TuiSettings = field(default_factory=TuiSettings)
    resolved_settings: ResolvedAppConfig = field(default_factory=ResolvedAppConfig)
    selected_sdk: str = "default"
    models_by_id: dict[str, ModelSelectionOption] = field(default_factory=dict)
    selected_model: ModelSelectionOption | None = None
    selected_reasoning: str | None = None
    streaming_widget: Static | None = None
    response_buffer: list[str] = field(default_factory=list)
    busy: bool = False
    dot_timer: Timer | None = None
    dot_count: int = 0
    got_first_token: bool = False
    session: Any = None
    input_tokens: int = 0
    output_tokens: int = 0
