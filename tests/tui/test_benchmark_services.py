from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.benchmark.workspace import BenchmarkWorkspace
from src.tui.benchmark.services.metrics_service import persist_benchmark_result


class _DummyModelManager:
    def __init__(self, base_dir: Path) -> None:
        self._workspace_mgr = BenchmarkWorkspace(base_dir=base_dir)

    def create_workspace(
        self,
        name: str,
        input_type: str = "rust_code",
        verification_method: str = "aeneas",
        overwrite: bool = False,
    ) -> Path:
        return self._workspace_mgr.create(
            name,
            input_type=input_type,
            verification_method=verification_method,
            overwrite=overwrite,
        )


@pytest.mark.asyncio
async def test_persist_benchmark_result_writes_reasoning_effort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace_manager = BenchmarkWorkspace(base_dir=tmp_path / "workspaces")
    workspace = workspace_manager.create("reasoning-run", verification_method="hax")

    async def fake_coverage(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "coverage_tool": "cargo-llvm-cov",
            "coverage_error": None,
            "coverage": None,
            "coverage_line_pct": None,
            "coverage_region_pct": None,
        }

    monkeypatch.setattr(
        "src.tui.benchmark.services.metrics_service.collect_llvm_cov_metrics",
        fake_coverage,
    )

    await persist_benchmark_result(
        workspace=workspace,
        pipeline_state=None,
        workspace_manager=workspace_manager,
        bench_log=lambda _line: None,
        model_id="chatgpt-5.3-codex",
        running_started_at=None,
        metrics_collector=None,
        last_turn_elapsed_seconds=1.0,
        input_tokens_run=10,
        output_tokens_run=20,
        response_length=30,
        reasoning_effort="xhigh",
        pipeline_summary={"tests_passed_once": False, "stages": []},
        save_pipeline_log_state=None,
    )

    payload = json.loads((workspace / "results" / "metrics.json").read_text(encoding="utf-8"))
    assert payload["meta"]["model"] == "chatgpt-5.3-codex"
    assert payload["meta"]["reasoning_effort"] == "xhigh"
