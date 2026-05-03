"""High-level benchmark orchestration helpers."""

from __future__ import annotations

from typing import Any

from rich.markup import escape
from textual.widgets import Static

from src.tui.benchmark.services.workspace_service import (
    prepare_manual_benchmark,
    prepare_predefined_benchmark,
)


async def run_benchmark(
    app: "BenchmarkApp",
    *,
    name: str,
    container: Any,
    text: str = "",
    predefined_task_id: str | None = None,
) -> None:
    """Prepare a workspace and hand off to the session controller."""

    if app.state.input_mode == "predefined_task":
        prepared = prepare_predefined_benchmark(
            loader=app._predefined_loader,
            model_manager=app._modelManager,
            name=name,
            task_id=predefined_task_id or "",
            verification_method=app.state.selected_verification_method or "aeneas",
        )
    else:
        prepared = prepare_manual_benchmark(
            model_manager=app._modelManager,
            name=name,
            input_text=text,
            mode=app.state.input_mode,
            verification_method=app.state.selected_verification_method or "aeneas",
        )

    await container.mount(Static(prepared.banner, classes="user-msg"))
    await container.mount(
        Static(f"[dim]Workspace: {prepared.workspace}[/dim]\n", classes="meta-msg")
    )
    container.scroll_end(animate=False)

    app.state.active_workspace = prepared.workspace
    await app.session_controller.run_session(
        workspace=prepared.workspace,
        system_prompt=prepared.system_prompt,
        user_prompt=prepared.user_prompt,
        mode=prepared.pipeline_mode,
        verification_method=prepared.verification_method,
        container=container,
    )


async def run_followup(app: "BenchmarkApp", *, prompt: str, container: Any) -> None:
    """Continue the active benchmark session with a user follow-up."""

    await container.mount(
        Static(f"[bold cyan]You:[/bold cyan] {escape(prompt)}", classes="user-msg")
    )
    container.scroll_end(animate=False)
    if app.state.active_workspace is not None:
        app.state.bench_log_file = open(
            app.state.active_workspace / "benchmark.log", "a", encoding="utf-8"
        )
        app.session_controller.bench_log("")
        app.session_controller.bench_log(f"User: {prompt}")
    try:
        await app.session_controller.run_session_turn(prompt, container)
        app.state.busy = False
        app._update_run_button_state()
        if app.state.active_workspace is not None and app._pipeline is not None:
            await app.session_controller.persist_benchmark_result(
                app.state.active_workspace, app._pipeline
            )
            await app.session_controller.handle_post_turn_completion(
                app.state.active_workspace, container
            )
    finally:
        if app.state.bench_log_file and not app.state.bench_log_file.closed:
            app.state.bench_log_file.close()
        app.state.bench_log_file = None


from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from src.tui.benchmark.screen import BenchmarkApp
