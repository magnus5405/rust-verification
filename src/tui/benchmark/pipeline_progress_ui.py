"""TUI-facing progress fractions for benchmark pipelines."""

from __future__ import annotations

from typing import Any


def substantive_step_count(pipeline: Any) -> int:
    """Return denominator for fractional progress while work remains.

    The terminal YAML stage named ``completed`` describes the recap turn but is
    not "work" in the same sense as prior stages — excluding it avoids the bar
    sitting near 100% while substantive verification stages are still running.
    """
    total = int(getattr(pipeline, "get_total_steps", lambda: 0)() or 0)
    if total <= 1:
        return total
    steps = getattr(pipeline, "steps", None)
    last_name = getattr(steps[-1], "stage_name", "") if steps else ""
    return total - 1 if last_name == "completed" else total


def pipeline_header_progress(pipeline: Any) -> tuple[int, int, int, int]:
    """Return *(percent_rounded, label_num, label_den, substantive_den)*."""

    total_all = int(getattr(pipeline, "get_total_steps", lambda: 0)() or 0)
    if total_all <= 0:
        return 0, 0, 0, 0

    active = int(getattr(pipeline, "get_current_step_index", lambda: 0)() or 0)
    substantive = substantive_step_count(pipeline)
    substantive = max(substantive, 1)

    finished = max(0, min(active, substantive))
    percent = min(100, int(round((finished / substantive) * 100)))

    label_cur = max(1, min(active + 1, total_all))
    return percent, label_cur, total_all, substantive
