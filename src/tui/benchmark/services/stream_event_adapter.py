"""Small state holder for benchmark stream event adaptation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StreamEventState:
    """Track tool-call metadata across streamed benchmark events."""

    tool_names: dict[str, str] = field(default_factory=dict)
    pending_writes: dict[str, str] = field(default_factory=dict)
    pending_edits: dict[str, dict[str, str]] = field(default_factory=dict)

    def reset(self) -> None:
        self.tool_names.clear()
        self.pending_writes.clear()
        self.pending_edits.clear()
