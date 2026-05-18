"""High-level benchmark orchestration helpers."""

from __future__ import annotations

# mypy: ignore-errors

from typing import Any

from rich.markup import escape
from textual.widgets import Static

from src.benchmark.orchestration.benchmark_configuration import BenchmarkConfigurationFactory
from src.benchmark.orchestration.benchmark_controller import (
    BenchmarkController,
)
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType
from src.tui.benchmark.services.workspace_service import (
    prepare_manual_benchmark,
    prepare_predefined_benchmark,
)
from src.models.model_capabilities import discover_model_capabilities_for_provider


async def run_benchmark(
    app: "BenchmarkApp",
    *,
    name: str,
    container: Any,
    text: str = "",
    predefined_task_id: str | None = None,
) -> None:
    """Prepare a workspace and hand off to the session controller."""

    if predefined_task_id:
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
    app.session_controller.scroll_output_container(container)

    app.state.active_workspace = prepared.workspace
    app._container = container
    controller = BenchmarkController(
        callback=app.session_controller.bench_log,
        model_manager=app._modelManager,
    )
    app._benchmark_controller = controller

    turn_type = (
        BenchmarkTurnType.SEQUENTIAL
        if app.state.selected_turn_type == "sequential"
        else BenchmarkTurnType.CONTINUOUS
    )

    config = BenchmarkConfigurationFactory.build_configuration(
        profile_id=app.state.provider_id,
        benchmark_name=name,
        pipeline_mode=prepared.pipeline_mode,
        verification_method=prepared.verification_method,
        workspace_root=prepared.workspace.parent,
        turn_type=turn_type,
        task_id=predefined_task_id or "",
        input_type=app.state.input_mode,
        input_text=text,
        prepared_workspace=prepared.workspace,
        stream_bridge=app.session_controller,
        max_retries=app.state.max_retries,
    )
    main_model = getattr(getattr(config, "models", None), "main_model", None)
    if main_model is not None:
        app.state.model_capabilities = discover_model_capabilities_for_provider(
            main_model.provider,
            main_model.model_name,
        )

    view = await controller.start_with_configuration(config)
    app._benchmark_view = view
    await view.wait()


async def run_followup(app: "BenchmarkApp", *, prompt: str, container: Any) -> None:
    """Continue the active benchmark session with a user follow-up."""

    await container.mount(
        Static(f"[bold cyan]You:[/bold cyan] {escape(prompt)}", classes="user-msg")
    )
    app.session_controller.scroll_output_container(container)
    if app.state.active_workspace is not None:
        app.state.bench_log_file = open(
            app.state.active_workspace / "benchmark.log", "a", encoding="utf-8"
        )
        app.session_controller.bench_log("")
        app.session_controller.bench_log(f"User: {prompt}")
    try:
        controller = getattr(app, "_benchmark_controller", None)
        view = getattr(app, "_benchmark_view", None)
        has_controller_session = (
            controller is not None and view is not None and view.is_benchmark_active()
        )
        has_legacy_active_session = (
            getattr(app, "_session", None) is not None
            or app._modelManager.get_active_session() is not None
        )
        if not has_controller_session and not has_legacy_active_session:
            raise RuntimeError("No active controller benchmark session.")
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
