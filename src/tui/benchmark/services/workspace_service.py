"""Workspace preparation helpers for benchmark runs."""

from __future__ import annotations

import shutil
from pathlib import Path

from src.benchmark.workspace import ensure_benchmark_dev_dependencies
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.models.model_manager import ModelManager
from src.tui.benchmark.services.pipeline_service import (
    prompts_for_manual_input,
    prompts_for_predefined_task,
)
from src.tui.benchmark.state import PreparedBenchmark


_IGNORED_CRATE_DIRS = {".git", "target"}


def _crate_source_path(input_text: str) -> Path:
    first_line = next((line.strip() for line in input_text.splitlines() if line.strip()), "")
    if not first_line:
        raise ValueError("Enter the path to a Rust crate directory.")

    path = Path(first_line).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()

    if not path.is_dir():
        raise ValueError(f"Cargo crate path is not a directory: {path}")
    if not (path / "Cargo.toml").is_file():
        raise ValueError(f"Cargo crate path must contain Cargo.toml: {path}")
    return path


def _ignore_crate_artifacts(_directory: str, names: list[str]) -> set[str]:
    return {name for name in names if name in _IGNORED_CRATE_DIRS}


def _copy_cargo_crate_into_workspace(source: Path, workspace: Path) -> None:
    config_path = workspace / "config.yaml"
    config_text = config_path.read_text(encoding="utf-8") if config_path.exists() else None

    shutil.copytree(
        source,
        workspace,
        dirs_exist_ok=True,
        ignore=_ignore_crate_artifacts,
    )

    if config_text is not None:
        config_path.write_text(config_text, encoding="utf-8")
    ensure_benchmark_dev_dependencies(workspace / "Cargo.toml")


def prepare_manual_benchmark(
    *,
    model_manager: ModelManager,
    name: str,
    input_text: str,
    mode: str,
    verification_method: str,
) -> PreparedBenchmark:
    workspace = model_manager.create_workspace(
        name,
        input_type=mode,
        verification_method=verification_method,
        overwrite=True,
    )
    if mode == "rust_code":
        (workspace / "src" / "lib.rs").write_text(input_text, encoding="utf-8")
        (workspace / "input.rs").write_text(input_text, encoding="utf-8")
    elif mode == "cargo_crate":
        crate_path = _crate_source_path(input_text)
        _copy_cargo_crate_into_workspace(crate_path, workspace)
        (workspace / "input.rs").write_text(str(crate_path), encoding="utf-8")
    else:
        (workspace / "input.rs").write_text(input_text, encoding="utf-8")
    system_prompt, user_prompt, pipeline_mode = prompts_for_manual_input(
        input_text=input_text,
        mode=mode,
        verification_method=verification_method,
    )
    return PreparedBenchmark(
        workspace=workspace,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        pipeline_mode=pipeline_mode,
        verification_method=verification_method,
        banner=f"[bold cyan]Benchmark:[/bold cyan] {name} ({mode})",
    )


def prepare_predefined_benchmark(
    *,
    loader: PredefinedTaskLoader,
    model_manager: ModelManager,
    name: str,
    task_id: str,
    verification_method: str | None = None,
) -> PreparedBenchmark:
    task = loader.resolve(task_id)
    effective_method = verification_method or task.verification_method
    workspace = model_manager.create_workspace(
        name,
        input_type=task.input_type,
        verification_method=effective_method,
        overwrite=True,
    )
    PredefinedTaskLoader.materialize(workspace, task, verification_method=effective_method)
    system_prompt, user_prompt, pipeline_mode = prompts_for_predefined_task(
        task,
        workspace,
        verification_method=effective_method,
    )
    return PreparedBenchmark(
        workspace=workspace,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        pipeline_mode=pipeline_mode,
        verification_method=effective_method,
        banner=(f"[bold cyan]Predefined task:[/bold cyan] {task.name} ({task.task_id})"),
    )
