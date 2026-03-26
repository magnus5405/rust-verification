"""Shared helpers for deciding when to retry benchmark runs after a failed Lean/lake build."""

from __future__ import annotations

import json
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
