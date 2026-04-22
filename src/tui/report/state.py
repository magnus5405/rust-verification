"""State models for the report TUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ReportScreenState:
    """Mutable UI state for report discovery and generation."""

    batch_paths: dict[str, Path] = field(default_factory=dict)
    discovering: bool = True
    generating: bool = False
