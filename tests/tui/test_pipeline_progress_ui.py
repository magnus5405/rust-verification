"""Unit tests for benchmark header progress math."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.pipeline import Pipeline
from src.tui.benchmark.pipeline_progress_ui import pipeline_header_progress


def test_pipeline_header_progress_excludes_completed_from_percent(tmp_path: Path) -> None:
    p = Pipeline.load("rust_code_aeneas", workspace_root=tmp_path)

    # Stage 0 (read_code): bar should start at 0%
    assert pipeline_header_progress(p) == (0, 1, 7, 6)

    p.change_task(5)  # jump to lean_verification (index 5)
    pct, cur, den, sub = pipeline_header_progress(p)
    assert den == 7
    assert sub == 6
    assert cur == 6
    assert pct == int(round(5 / 6 * 100))

    p.change_task(1)  # terminal completed (index 6)
    assert pipeline_header_progress(p) == (100, 7, 7, 6)
