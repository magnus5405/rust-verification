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
    subagent_names_by_call_id: dict[str, str] = field(default_factory=dict)
    subagent_names_by_agent_id: dict[str, str] = field(default_factory=dict)
    subagent_keys_by_call_id: dict[str, str] = field(default_factory=dict)
    subagent_keys_by_agent_id: dict[str, str] = field(default_factory=dict)
    subagent_titles_by_key: dict[str, str] = field(default_factory=dict)
    subagent_status_by_key: dict[str, str] = field(default_factory=dict)
    subagent_log_widgets: dict[str, object] = field(default_factory=dict)
    subagent_message_widgets: dict[str, object] = field(default_factory=dict)
    subagent_message_buffers: dict[str, list[str]] = field(default_factory=dict)
    subagent_reasoning_widgets: dict[str, object] = field(default_factory=dict)
    subagent_reasoning_buffers: dict[str, list[str]] = field(default_factory=dict)
    subagent_tool_buffers: dict[str, list[str]] = field(default_factory=dict)
    subagent_tool_call_keys: dict[str, str] = field(default_factory=dict)
    recorded_native_subagents: set[str] = field(default_factory=set)

    def reset(self) -> None:
        self.tool_names.clear()
        self.pending_writes.clear()
        self.pending_edits.clear()
        self.permission_request_tool_call_ids.clear()
        self.permission_request_tool_names.clear()
        self.denied_tool_calls.clear()
        self.displayed_permission_denials.clear()
        self.subagent_names_by_call_id.clear()
        self.subagent_names_by_agent_id.clear()
        self.subagent_keys_by_call_id.clear()
        self.subagent_keys_by_agent_id.clear()
        self.subagent_titles_by_key.clear()
        self.subagent_status_by_key.clear()
        self.subagent_log_widgets.clear()
        self.subagent_message_widgets.clear()
        self.subagent_message_buffers.clear()
        self.subagent_reasoning_widgets.clear()
        self.subagent_reasoning_buffers.clear()
        self.subagent_tool_buffers.clear()
        self.subagent_tool_call_keys.clear()
        self.recorded_native_subagents.clear()
