"""State models used by the benchmark TUI."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from textual.timer import Timer
from textual.widgets import Static

from src.utils.client_id import SDKClientKind


if TYPE_CHECKING:
    from src.benchmark.benchmark import BenchmarkMetricsCollector


@dataclass
class BenchmarkUiState:
    """Mutable benchmark TUI state."""

    sdk_id: str = "copilot"
    provider_id: str = "default"
    provider_config: dict[str, Any] | None = None
    model_capabilities: Any | None = None
    saved_sdk_option: SDKClientKind = SDKClientKind.COPILOT_CLIENT
    model_id: str = ""
    reasoning: str | None = None
    config_error: str | None = None
    input_mode: str = "rust_code"
    selected_verification_method: str | None = None
    selected_turn_type: str = "continuous"
    max_retries: int = 1
    busy: bool = False
    benchmark_active: bool = False
    active_benchmark_name: str = ""
    active_workspace: Path | None = None
    manual_end_requested: bool = False
    running_started_at: float | None = None
    running_timer: Timer | None = None
    streaming_widget: Static | None = None
    response_buffer: list[str] = field(default_factory=list)
    got_first_token: bool = False
    reasoning_widget: Static | None = None
    reasoning_buffer: list[str] = field(default_factory=list)
    live_output_widget: Static | None = None
    live_output_lines: list[str] = field(default_factory=list)
    live_output_title: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    step_mode: str | None = None
    step_index: int = 0
    tool_names: dict[str, str] = field(default_factory=dict)
    pending_writes: dict[str, str] = field(default_factory=dict)
    pending_edits: dict[str, dict[str, str]] = field(default_factory=dict)
    bench_log_file: io.TextIOWrapper | None = None
    progress_total_steps: int = 0
    progress_completed_steps: int = 0
    benchmark_metrics_collector: BenchmarkMetricsCollector | None = None
    benchmark_pipeline_state: Any = None
    run_input_tokens_total: int = 0
    run_output_tokens_total: int = 0
    session_context_token_limit: int | None = None
    session_context_current_tokens: int | None = None
    session_context_messages_length: int | None = None
    last_llm_turn_elapsed_seconds: float = 0.0
    last_turn_session_error: str | None = None
    benchmark_turns_completed: int = 0


@dataclass
class PreparedBenchmark:
    """Workspace and prompts prepared for a benchmark run."""

    workspace: Path
    system_prompt: str
    user_prompt: str
    pipeline_mode: str
    verification_method: str
    banner: str
