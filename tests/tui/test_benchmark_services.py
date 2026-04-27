from __future__ import annotations

from pathlib import Path

from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.instructions.prompt import RUST_CODE_PROMPT_AENEAS, RUST_CODE_PROMPT_HAX
from src.tui.benchmark.services.workspace_service import (
    prepare_manual_benchmark,
    prepare_predefined_benchmark,
)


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


def test_prepare_manual_benchmark_uses_aeneas_pipeline_mode(tmp_path: Path) -> None:
    model_manager = _DummyModelManager(tmp_path / "workspaces")

    prepared = prepare_manual_benchmark(
        model_manager=model_manager,
        name="manual-aeneas",
        input_text="pub fn add(x: u8, y: u8) -> u8 { x + y }",
        mode="rust_code",
        verification_method="aeneas",
    )

    assert prepared.pipeline_mode == "rust_code_aeneas"
    assert prepared.verification_method == "aeneas"
    assert prepared.system_prompt == RUST_CODE_PROMPT_AENEAS.format(max_retries=3)


def test_prepare_predefined_benchmark_respects_verification_override(tmp_path: Path) -> None:
    tasks_root = tmp_path / "tasks"
    task_dir = tasks_root / "demo" / "task_slug"
    task_dir.mkdir(parents=True)
    (task_dir / "task.yaml").write_text(
        "task_id: example_task\n"
        "name: Example Task\n"
        "input_type: rust_code\n"
        "verification_method: aeneas\n",
        encoding="utf-8",
    )
    (task_dir / "input.rs").write_text("pub fn sub(x: u8, y: u8) -> u8 { x - y }\n", encoding="utf-8")

    loader = PredefinedTaskLoader(tasks_root=tasks_root)
    model_manager = _DummyModelManager(tmp_path / "workspaces")

    prepared = prepare_predefined_benchmark(
        loader=loader,
        model_manager=model_manager,
        name="predef-hax",
        task_id="example_task",
        verification_method="hax",
    )

    cfg = BenchmarkWorkspace.load_config(prepared.workspace)

    assert prepared.pipeline_mode == "rust_code"
    assert prepared.verification_method == "hax"
    assert prepared.system_prompt == RUST_CODE_PROMPT_HAX.format(max_retries=3)
    assert cfg.verification_method == "hax"
