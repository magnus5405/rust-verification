from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any, Callable

from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    PipelineType,
    TaskConfiguration,
)
from src.models.config.config import ModelConfiguration

from src.benchmark.orchestration.specialist_runner import SpecialistRunnerFactory, SpecialistRunner
from src.benchmark.orchestration.benchmark_session import (
    BenchmarkSessionBridge,
    BenchmarkSessionOutcome,
    HeadlessBenchmarkBridge,
    PIPELINE_TOOL_TO_SUBAGENT_AGENTS,
    run_copilot_benchmark_session,
)
from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.pipeline import Pipeline
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.model_interface import ModelSelectionOption, SDKClient
from src.models.model_manager import ModelManager
from src.models.provider_profiles import copilot_provider_config_for_provider
from src.models.tooldefs import helpers as tool_helpers
from src.models.tooldefs.helpers import run_cmd
from src.models.tools import ToolDef, ToolRuntime, initialize_tool_defs
from src.tui.models import ResolvedProviderConfig
from src.tui.settings import resolve_runtime_settings



def _model_configuration_for_provider(provider: ResolvedProviderConfig) -> ModelConfiguration:
    return ModelConfiguration(
        model_name=provider.model,
        provider=provider,
        client_id="copilot",
        reasoning_effort=provider.reasoning_effort or None,
    )


def resolve_profile_model_config(
    profile_id: str | None = None,
) -> tuple[ModelConfiguration, ModelConfiguration | None]:
    """Resolve main and optional subagent model configs for a provider profile."""

    resolved = resolve_runtime_settings()
    selected_profile = profile_id or resolved.selected_provider
    provider = resolved.providers.get(selected_profile)
    if provider is None:
        provider = ResolvedProviderConfig(provider_id=selected_profile, type=selected_profile)

    main = _model_configuration_for_provider(provider)
    subagent = None
    if provider.subagent_profile_id:
        subagent_provider = resolved.providers.get(provider.subagent_profile_id)
        if subagent_provider is not None:
            subagent = _model_configuration_for_provider(subagent_provider)
    return main, subagent


def configuration_for_profile(
    *,
    profile_id: str | None,
    benchmark_name: str,
    pipeline_mode: str,
    verification_method: str,
    workspace_root: Path,
    turn_type: BenchmarkTurnType,
    task_id: str | None = None,
    input_type: str = "rust_code",
    input_text: str = "",
    prepared_workspace: Path | None = None,
    repeat_index: int | None = None,
    stream_bridge: BenchmarkSessionBridge | None = None,
    max_retries: int = 1,
) -> BenchmarkConfiguration:
    """Build a benchmark configuration from the selected runtime provider profile."""

    model, subagent = resolve_profile_model_config(profile_id)
    return BenchmarkConfiguration(
        model=model,
        subagent=subagent,
        task=TaskConfiguration(
            benchmark_name=benchmark_name,
            task_type=PipelineType(pipeline_mode),
            turn_type=turn_type,
            verification_method=verification_method,
            task_id=task_id,
            input_type=input_type,
            input_text=input_text,
            prepared_workspace=prepared_workspace,
            repeat_index=repeat_index,
        ),
        max_retries=max_retries,
        workspace_root=workspace_root,
        profile_id=profile_id,
        stream_bridge=stream_bridge,
    )


class BenchmarkController:
    """Single benchmark session entrypoint used by CLI and TUI."""

    _model_manager: ModelManager
    _pipeline: Pipeline
    _runtime: ToolRuntime
    _callback: Callable[[str], None]
    _available_tools: list[Callable[[ToolRuntime], ToolDef]]
    _initialized_tools: list[ToolDef]

    def __init__(
        self,
        callback: Callable[[str], None],
        *,
        model_manager: ModelManager | None = None,
    ) -> None:
        self._callback = callback
        self._model_manager = model_manager or ModelManager(callback)
        self._active_view: BenchmarkView | None = None

    def _boot_(self) -> None:
        self._model_manager = ModelManager(self._callback)

    async def start_with_configuration(self, config: BenchmarkConfiguration) -> BenchmarkView:
        """Validate configuration, create a view, and start the benchmark task."""

        await self._validate_model(config.model)
        if config.subagent is not None:
            await self._validate_model(config.subagent)

        benchmark_dir = self._resolve_workspace(config)
        self._initialize_controller_state(config, benchmark_dir)
        view = BenchmarkView(workspace=benchmark_dir, on_end=self.abort)
        self._active_view = view

        task = asyncio.create_task(
            self._run_with_configuration(config, benchmark_dir, view),
            name=f"benchmark:{config.task.benchmark_name}",
        )
        view.bind_task(task)
        return view

    def _initialize_controller_state(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
    ) -> None:
        self._available_tools = initialize_tool_defs()
        self._pipeline = Pipeline.load(
            config.task.task_type.value,
            workspace_root=workspace,
            turn_type=config.task.turn_type,
        )
        self._model_manager.set_pipeline(self._pipeline)

    async def abort(self) -> None:
        await self._model_manager.stop_session()

    async def _validate_model(self, model: ModelConfiguration) -> None:
        available_clients = self._model_manager.get_available_clients()
        if model.client_id not in available_clients:
            raise RuntimeError(
                f"Client '{model.client_id}' specified in the configuration is not available. "
                f"Available clients: {available_clients}"
            )

        client: SDKClient = self._model_manager.get_client(model.client_id)
        available_models: list[ModelSelectionOption] = await client.list_models()
        if model.model_name and model.model_name not in [option.id for option in available_models]:
            raise RuntimeError(
                f"Model '{model.model_name}' is not available for client '{model.client_id}'. "
                f"Available models: {[option.id for option in available_models]}"
            )

    def _resolve_workspace(self, config: BenchmarkConfiguration) -> Path:
        if config.task.prepared_workspace is not None:
            workspace = config.task.prepared_workspace.resolve()
            workspace.mkdir(parents=True, exist_ok=True)
            return workspace

        manager = BenchmarkWorkspace(base_dir=config.workspace_root)
        workspace = manager.create(
            config.task.benchmark_name,
            input_type=config.task.input_type,
            verification_method=config.task.verification_method,
            overwrite=False,
        )
        if config.task.input_text:
            if config.task.input_type == "rust_code":
                (workspace / "src" / "lib.rs").write_text(
                    config.task.input_text,
                    encoding="utf-8",
                )
            (workspace / "input.rs").write_text(config.task.input_text, encoding="utf-8")
        return workspace

    async def _run_with_configuration(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        if config.task.turn_type == BenchmarkTurnType.SEQUENTIAL:
            outcome = await self.run_sequential_benchmark(config, workspace, view)
        else:
            outcome = await self.run_continuous_benchmark(config, workspace, view)
        view.outcome = outcome
        view.session_error = outcome.session_error
        view.completed = True
        view.is_active = False
        self._play_completion_sound(outcome.session_error is None)
        return outcome

    async def run_continuous_benchmark(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        return await self._run_single_controller_session(
            config,
            workspace,
            view,
            pipeline_state=self._pipeline,
        )

    async def run_sequential_benchmark(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        bridge = self._stream_bridge(config, view)
        view.add_log_entry("[session] Sequential mode selected; starting one session per stage.")

        def _seq_tool_line(line: str) -> None:
            view.publish("tool_output", line.rstrip("\n"))
            bridge.on_tool_output(line.rstrip("\n"))

        await self._prepare_verification_workspace(
            workspace,
            config.task.verification_method,
            _seq_tool_line,
        )
        pipeline = self._pipeline
        aggregate = BenchmarkSessionOutcome(pipeline_state=pipeline)
        handoff_context = "No previous stage context yet."

        for step_index, step in enumerate(pipeline.steps):
            pipeline.active_step = step_index
            pipeline.current_stage_passed = step.goal == "NONE"
            self._model_manager.set_pipeline(pipeline)
            prompt = self._sequential_stage_prompt(pipeline, step_index, handoff_context)
            view.add_log_entry(
                f"[session] Sequential stage {step_index + 1}/{pipeline.get_total_steps()}: "
                f"{step.stage_name}"
            )
            outcome = await self._run_single_controller_session(
                config,
                workspace,
                view,
                pipeline_state=pipeline,
                stage_index=step_index,
                user_prompt_override=prompt,
                prepare_workspace=False,
            )

            aggregate.input_tokens += outcome.input_tokens
            aggregate.output_tokens += outcome.output_tokens
            aggregate.llm_turn_seconds += outcome.llm_turn_seconds
            aggregate.response_text = outcome.response_text
            aggregate.pipeline_state = outcome.pipeline_state or pipeline
            if outcome.session_error:
                aggregate.session_error = outcome.session_error
                return aggregate

            handoff_context = self._sequential_handoff_context(pipeline, step_index)
            if step_index < pipeline.get_total_steps() - 1:
                pipeline.active_step = step_index + 1
                pipeline.current_stage_passed = pipeline.current_step().goal == "NONE"

        return aggregate

    def _extract_subagent_configuration_from_benchmark_configuration(
        self,
        config: BenchmarkConfiguration,
    ) -> ModelConfiguration:
        """Extract the subagent configuration from a BenchmarkConfiguration, falling back to the main model configuration
        if a subagent profile is not defined"""
        if config.subagent is not None:
            return config.subagent
        return config.model

    async def _run_single_controller_session(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
        *,
        pipeline_state: Pipeline | None = None,
        stage_index: int | None = None,
        user_prompt_override: str | None = None,
        prepare_workspace: bool = True,
    ) -> BenchmarkSessionOutcome:
        workspace_mgr = BenchmarkWorkspace(base_dir=workspace.parent)
        bridge = self._stream_bridge(config, view)
        pipeline_mode = config.task.task_type.value
        verification_method = config.task.verification_method
        pipeline = pipeline_state or self._pipeline
        if stage_index is not None:
            pipeline.active_step = stage_index
            pipeline.current_stage_passed = pipeline.current_step().goal == "NONE"
        self._model_manager.set_pipeline(pipeline)
        bridge.on_pipeline_initialized(pipeline)
        self._available_tools = initialize_tool_defs()
        tool_names = self._method_tool_names(
            pipeline_mode,
            workspace,
            config.task.turn_type,
            stage_index=stage_index,
        )
        skill_names = self._stage_skill_names(pipeline, stage_index)
        custom_agent_names = self._stage_custom_agent_names(pipeline, stage_index)
        enable_mcp_servers = self._enable_mcp_servers(pipeline, stage_index)

        def _bench_log_write(text: str) -> None:
            view.add_log_entry(text.rstrip("\n"))
            log_path = workspace / "benchmark.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(text)
                if not text.endswith("\n"):
                    handle.write("\n")

        def _tool_line(line: str) -> None:
            view.publish("tool_output", line.rstrip("\n"))
            _bench_log_write(line if line.endswith("\n") else f"{line}\n")
            bridge.on_tool_output(line.rstrip("\n"))

        provider_id: str = config.model.provider.provider_id
        system_prompt = pipeline.get_system_prompt()
        _bench_log_write(f"=== Benchmark started: {workspace.name} ({pipeline_mode}) ===\n")
        _bench_log_write(f"Workspace: {workspace}\n")
        _bench_log_write(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        _bench_log_write(f"Provider: {provider_id}\n")
        _bench_log_write(f"Model: {config.model.model_name}\n")
        _bench_log_write(f"Reasoning effort: {config.model.reasoning_effort}\n")
        _bench_log_write(f"System prompt:\n```md\n{system_prompt}\n```\n\n")

        if prepare_workspace:
            await self._prepare_verification_workspace(workspace, verification_method, _tool_line)

        subagent_model = self._extract_subagent_configuration_from_benchmark_configuration(config)

        specialist_factory = SpecialistRunnerFactory(
            client=subagent_model.client_id,
            model_manager=self._model_manager,
            model_id=subagent_model.model_name,
            reasoning=subagent_model.reasoning_effort,
            provider_id=subagent_model.provider.provider_id,
            provider_config=subagent_model.provider,
            bench_log=lambda line: _bench_log_write(f"{line}\n"),
            workspace=workspace,
            event_log=lambda event: None,
            #TODO: Add skill directories to subagent configuration
            skill_directories=[],
            logger=lambda line: _bench_log_write(f"{line}\n"),
        )

        specialist: SpecialistRunner = specialist_factory.get_runner()

        no_subagent_defined: bool
        if config.subagent is None:
            no_subagent_defined = True
        else:
            no_subagent_defined = False

        outcome = await run_copilot_benchmark_session(
            modelManager=self._model_manager,
            sdk=config.model.client_id,
            workspace=workspace,
            workspace_mgr=workspace_mgr,
            pipeline_mode=pipeline_mode,
            model_id=config.model.model_name,
            reasoning=config.model.reasoning_effort,
            task_definition_id=config.task.task_id,
            specialist_runner=specialist,
            on_tool_output=_tool_line,
            stream_bridge=bridge,
            running_started_at=time.monotonic(),
            bench_log_write=_bench_log_write,
            provider_id=config.model.provider.provider_id,
            provider_config=copilot_provider_config_for_provider(config.model.provider),
            lean_retry_max_turns=1,
            tool_names=tool_names,
            use_native_custom_agents=no_subagent_defined,
            retry_prompt_factory=self._retry_prompt,
            pipeline_completion_predicate=self._pipeline_complete,
            pipeline_state=pipeline,
            turn_type=config.task.turn_type,
            user_prompt_override=user_prompt_override,
            enable_mcp_servers=enable_mcp_servers,
            skill_names=skill_names,
            custom_agent_names=custom_agent_names,
        )
        if outcome.pipeline_state is not None:
            self._pipeline = outcome.pipeline_state
        return outcome

    def _stream_bridge(
        self,
        config: BenchmarkConfiguration,
        view: BenchmarkView,
    ) -> BenchmarkSessionBridge:
        if isinstance(config.stream_bridge, BenchmarkSessionBridge):
            return config.stream_bridge
        return HeadlessBenchmarkBridge(on_visible=lambda text: view.publish("stream", text))

    def _method_tool_names(
        self,
        pipeline_mode: str,
        workspace: Path,
        turn_type: BenchmarkTurnType,
        *,
        stage_index: int | None = None,
    ) -> set[str]:
        pipeline = Pipeline.load(pipeline_mode, workspace_root=workspace, turn_type=turn_type)
        names: set[str] = {
            "read_file",
            "list_files",
            "list_tasks",
            "get_current_task_description",
        }
        if stage_index is not None:
            step = pipeline.steps[stage_index]
            names.update(step.tools)
            if step.goal and step.goal != "NONE":
                names.add(step.goal)
            return names
        names.update({"advance_to_next_task", "return_to_previous_task"})
        for step in pipeline.steps:
            names.update(step.tools)
            if step.goal and step.goal != "NONE":
                names.add(step.goal)
        return names

    @staticmethod
    def _stage_skill_names(pipeline: Pipeline, stage_index: int | None) -> set[str] | None:
        if stage_index is None:
            return None
        step = pipeline.steps[stage_index]
        names = {name for name in step.skills if name}
        for tool_name in (*step.tools, step.goal):
            names.update(PIPELINE_TOOL_TO_SUBAGENT_AGENTS.get(tool_name, set()))
        return names

    @staticmethod
    def _stage_custom_agent_names(pipeline: Pipeline, stage_index: int | None) -> set[str] | None:
        if stage_index is None:
            return None
        names: set[str] = set()
        step = pipeline.steps[stage_index]
        for tool_name in (*step.tools, step.goal):
            names.update(PIPELINE_TOOL_TO_SUBAGENT_AGENTS.get(tool_name, set()))
        return names

    @staticmethod
    def _enable_mcp_servers(pipeline: Pipeline, stage_index: int | None) -> bool:
        if "aeneas" not in pipeline.name:
            return False
        if stage_index is None:
            return True
        return any(tool.startswith("lean-lsp-") for tool in pipeline.steps[stage_index].tools)

    #TODO: move this to prompt
    @staticmethod
    def _sequential_stage_prompt(
        pipeline: Pipeline,
        step_index: int,
        handoff_context: str,
    ) -> str:
        step = pipeline.steps[step_index]
        return (
            f"You are running sequential benchmark stage {step_index + 1}/"
            f"{pipeline.get_total_steps()}: {step.stage_name}.\n\n"
            f"Current task:\n{step.prompt}\n\n"
            f"Handoff context from previous stages:\n{handoff_context}\n\n"
            "Continue from the existing workspace state. Use only the tools exposed in this "
            "session for this stage. When this stage's objective is complete, stop and report "
            "the concise result for the controller handoff."
        )

    @staticmethod
    def _sequential_handoff_context(pipeline: Pipeline, step_index: int) -> str:
        summary = pipeline.summary()
        recent = summary.get("stages", [])[-6:]
        recent_lines = [
            f"- {item.get('stage')}: {item.get('tool_name')} exit={item.get('exit_code')}"
            for item in recent
            if isinstance(item, dict)
        ]
        flags = ", ".join(
            f"{key}={value}"
            for key, value in summary.items()
            if key != "stages" and isinstance(value, bool)
        )
        stage_name = pipeline.steps[step_index].stage_name
        lines = [f"Completed stage: {stage_name}", f"Pipeline flags: {flags}"]
        if recent_lines:
            lines.append("Recent tool results:")
            lines.extend(recent_lines)
        return "\n".join(lines)

    async def _prepare_verification_workspace(
        self,
        workspace: Path,
        verification_method: str,
        on_output: Callable[[str], None],
    ) -> None:
        if verification_method == "hax":
            package_cache = tool_helpers.LEAN_HAX_WARMUP_PACKAGES
            cache_state = "available" if package_cache.is_dir() else "not found"
            on_output(f"Hax mode: Lean warm package cache {cache_state} at {package_cache}.")
            return
        if verification_method != "aeneas":
            return
        on_output("Aeneas mode: preparing proof workspace.")
        await aeneas_init(workspace, on_output)
        output = await run_cmd(
            "lake",
            "build",
            cwd=workspace / "proofs",
            on_output=on_output,
            timeout=600,
        )
        if output["exit_code"] != 0:
            raise RuntimeError(
                "Initial 'lake build' failed during pre-session workspace initialization."
            )

    #TODO: Move this to prompt.py?
    @staticmethod
    def _retry_prompt(_workspace: Path, attempt: int, max_attempts: int) -> str:
        return (
            f"You have been started again for benchmark attempt {attempt}/{max_attempts}. "
            "Continue from the existing workspace state. Call get_current_task_description "
            "to inspect the current pipeline task, then finish the remaining verification work."
        )

    @staticmethod
    def _pipeline_complete(pipeline: Any) -> bool:
        total_steps = int(getattr(pipeline, "get_total_steps", lambda: 0)() or 0)
        current_step = int(getattr(pipeline, "get_current_step_index", lambda: 0)() or 0)
        reached_terminal_step = total_steps <= 0 or current_step >= total_steps - 1
        return reached_terminal_step and bool(getattr(pipeline, "lake_passed", False))

    @staticmethod
    def _play_completion_sound(success: bool) -> None:
        if not sys.stdout.isatty():
            return
        frequency = 880 if success else 220
        try:
            sys.stdout.write("\a")
            sys.stdout.flush()
            del frequency
        except OSError:
            return
