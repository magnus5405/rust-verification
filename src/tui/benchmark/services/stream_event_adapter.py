"""Small state holder for benchmark stream event adaptation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StreamEventState:
    """Track tool-call metadata across streamed benchmark events."""

    tool_names: dict[str, str] = field(default_factory=dict)
    pending_writes: dict[str, str] = field(default_factory=dict)
    pending_edits: dict[str, dict[str, str]] = field(default_factory=dict)
    permission_request_tool_call_ids: dict[str, str] = field(default_factory=dict)
    permission_request_tool_names: dict[str, str] = field(default_factory=dict)
    denied_tool_calls: dict[str, object] = field(default_factory=dict)
    displayed_permission_denials: set[str] = field(default_factory=set)

    def reset(self) -> None:
        self.tool_names.clear()
        self.pending_writes.clear()
        self.pending_edits.clear()
        self.permission_request_tool_call_ids.clear()
        self.permission_request_tool_names.clear()
        self.denied_tool_calls.clear()
        self.displayed_permission_denials.clear()
