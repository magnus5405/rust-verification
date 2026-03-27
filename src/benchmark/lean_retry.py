"""Shared helpers for deciding when to retry benchmark runs after a failed Lean/lake build."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

MAX_LEAN_AGENT_TURNS = 3


def load_run_metrics(workspace: Path) -> dict[str, Any] | None:
    metrics_path = workspace / "results" / "metrics.json"
    if not metrics_path.is_file():
        return None
    try:
        raw = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if isinstance(raw, dict):
        return raw
    return None


def _load_pipeline_stages(workspace: Path) -> dict[str, Any] | None:
    stages_path = workspace / "results" / "pipeline_stages.json"
    if not stages_path.is_file():
        return None
    try:
        raw = json.loads(stages_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if isinstance(raw, dict):
        return raw
    return None


def lean_build_success(metrics: dict[str, Any] | None) -> bool:
    if not metrics:
        return False
    lean = metrics.get("lean") or {}
    if not isinstance(lean, dict):
        return False
    return bool(lean.get("lean_build_success"))


def lake_failure_excerpt(workspace: Path, *, max_chars: int = 1500) -> str:
    data = _load_pipeline_stages(workspace)
    if not data:
        return ""
    stages = data.get("stages")
    if not isinstance(stages, list):
        return ""

    for stage in reversed(stages):
        if not isinstance(stage, dict):
            continue
        if stage.get("stage") != "lake_build":
            continue
        if int(stage.get("exit_code", 0)) == 0:
            return ""
        stderr = stage.get("stderr")
        stdout = stage.get("stdout")
        text = ""
        if isinstance(stderr, str) and stderr.strip():
            text = stderr.strip()
        elif isinstance(stdout, str) and stdout.strip():
            text = stdout.strip()
        if not text:
            return ""
        if len(text) <= max_chars:
            return text
        return text[: max_chars - 20] + "\n... (truncated) ..."
    return ""


def retry_prompt_after_failed_lean(
    workspace: Path,
    *,
    attempt: int,
    max_attempts: int,
) -> str:
    excerpt = lake_failure_excerpt(workspace)
    guidance = (
        "Previous turn ended with lake_build failure (lean_build_success=false).\n"
        f"Start retry turn {attempt}/{max_attempts}.\n"
        "Mandatory recovery flow:\n"
        "1) Return to STAGE 4 (ADD HAX ANNOTATIONS).\n"
        "2) Strengthen preconditions/contracts in src/lib.rs so extracted Lean obligations are provable.\n"
        "3) Run cargo_build, then cargo_hax_into_lean, then lake_build.\n"
        "4) If lake_build fails again, repeat from hax annotation stage within this turn.\n"
        "5) Do not stop until lake_build exit_code is 0 or retries are exhausted.\n"
        "6) Do not edit generated Lean files under proofs/lean/.\n"
        "7) Do not ask questions. Continue autonomously."
    )
    if excerpt:
        guidance += f"\n\nLatest lake_build failure excerpt:\n```\n{excerpt}\n```"
    return guidance


async def run_lean_retry_loop(
    *,
    workspace: Path,
    max_turns: int,
    initial_user_prompt: str,
    bench_log_write: Callable[[str], None],
    run_turn: Callable[[str], Awaitable[Any]],
    task_id: str,
    model: str,
    run_name: str,
    logger_warning: Callable[..., None],
) -> Any:
    """Run up to *max_turns* Copilot sessions until ``lean_build_success`` or stop conditions.

    Production ``benchmark run`` uses ``run_copilot_benchmark_session(lean_retry_max_turns=…)``
    so retries reuse one session; this helper is for tests or a fresh session per turn.

    For each repeat in ``benchmark run``:

    1. Log ``=== Benchmark agent turn N/max ===`` to *bench_log_write*.
    2. Await ``run_turn(prompt)`` — first with *initial_user_prompt*, then with
       :func:`retry_prompt_after_failed_lean` when the last ``metrics.json`` reports
       ``lean_build_success=false``.
    3. Reload ``results/metrics.json``; break if :func:`lean_build_success` is true.
    4. Break on ``session_error`` on the outcome (must have ``session_error`` attr).
    5. After attempt *max_turns*, break if lake still failed.
    6. Otherwise log *logger_warning* and continue with the recovery prompt.

    Returns the last :func:`run_turn` outcome (same object the caller's session runner returns).
    """
    if max_turns < 1:
        raise ValueError("max_turns must be >= 1")
    current_prompt = initial_user_prompt
    outcome: Any = None
    for attempt in range(1, max_turns + 1):
        bench_log_write(
            f"\n=== Benchmark agent turn {attempt}/{max_turns} ===\n"
        )
        outcome = await run_turn(current_prompt)
        metrics = load_run_metrics(workspace)
        if lean_build_success(metrics):
            break
        if getattr(outcome, "session_error", None):
            bench_log_write(
                f"[lean retry] Stopping retries (session_error): "
                f"{outcome.session_error!r}\n"
            )
            break
        if attempt == max_turns:
            bench_log_write(
                "[lean retry] Max agent turns reached; "
                "lake build still not successful.\n"
            )
            break
        logger_warning(
            "[%s | %s] %s lean_build_success=false after turn %d/%d; retrying",
            task_id,
            model,
            run_name,
            attempt,
            max_turns,
        )
        bench_log_write(
            f"[lean retry] scheduling turn {attempt + 1}/{max_turns} "
            "with recovery prompt\n"
        )
        current_prompt = retry_prompt_after_failed_lean(
            workspace,
            attempt=attempt + 1,
            max_attempts=max_turns,
        )
    return outcome
