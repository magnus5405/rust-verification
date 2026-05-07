from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.benchmark.workspace import BenchmarkWorkspace
from src.tui.benchmark.services.workspace_service import prepare_manual_benchmark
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


def test_prepare_manual_benchmark_copies_cargo_crate(tmp_path: Path) -> None:
    crate = tmp_path / "source-crate"
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text(
        (
            '[package]\nname = "source_crate"\nversion = "0.1.0"\nedition = "2021"\n'
            '\n[dev-dependencies]\nproptest = "0.1.0"\n'
        ),
        encoding="utf-8",
    )
    (crate / "src" / "lib.rs").write_text("pub fn answer() -> u32 { 42 }\n", encoding="utf-8")
    (crate / "config.yaml").write_text("crate_config: true\n", encoding="utf-8")

    manager = _DummyModelManager(tmp_path / "workspaces")
    prepared = prepare_manual_benchmark(
        model_manager=manager,
        name="crate-run",
        input_text=str(crate),
        mode="cargo_crate",
        verification_method="aeneas",
    )

    cargo_toml = (prepared.workspace / "Cargo.toml").read_text(encoding="utf-8")
    assert 'name = "source_crate"' in cargo_toml
    assert '[dev-dependencies]' in cargo_toml
    assert 'proptest = "1.11.0"' in cargo_toml
    assert 'cargo-llvm-cov = "0.8.5"' in cargo_toml
    assert (prepared.workspace / "src" / "lib.rs").read_text(encoding="utf-8") == (
        "pub fn answer() -> u32 { 42 }\n"
    )
    assert (prepared.workspace / "input.rs").read_text(encoding="utf-8") == str(crate)
    assert "crate-run" in (prepared.workspace / "config.yaml").read_text(encoding="utf-8")
    assert "crate_config" not in (prepared.workspace / "config.yaml").read_text(encoding="utf-8")


def test_prepare_manual_benchmark_rejects_non_crate_path(tmp_path: Path) -> None:
    manager = _DummyModelManager(tmp_path / "workspaces")

    with pytest.raises(ValueError, match="Cargo.toml"):
        prepare_manual_benchmark(
            model_manager=manager,
            name="bad-crate-run",
            input_text=str(tmp_path),
            mode="cargo_crate",
            verification_method="aeneas",
        )
