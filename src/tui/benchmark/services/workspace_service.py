"""Workspace preparation helpers for benchmark runs."""

from __future__ import annotations

from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.models.model_manager import ModelManager
from src.tui.benchmark.services.pipeline_service import (
    prompts_for_manual_input,
    prompts_for_predefined_task,
)
from src.tui.benchmark.state import PreparedBenchmark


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
