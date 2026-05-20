from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from src.benchmark import prewarm as verification_prewarm
from src.benchmark.aeneas_util import aeneas_init, ensure_aeneas_mcp_project_shell
from src.benchmark.loader.predefined import PredefinedTaskLoader
from src.benchmark.orchestration.benchmark_data import (
    BenchmarkConfiguration,
    BenchmarkTurnType,
    TaskConfiguration,
)
from src.models.config.config import ModelConfiguration

from src.benchmark.orchestration.specialist_runner import SpecialistRunnerFactory, SpecialistRunner
from src.benchmark.orchestration.benchmark_format import write_benchmark_session_trace
from src.benchmark.orchestration.benchmark_session import (
    BenchmarkSessionBridge,
    BenchmarkSessionOutcome,
    HeadlessBenchmarkBridge,
    PIPELINE_TOOL_TO_SUBAGENT_AGENTS,
    benchmark_skill_directories,
    run_benchmark_session,
)
from src.benchmark.orchestration.benchmark_view import BenchmarkView
from src.benchmark.pipeline import Pipeline
from src.benchmark.workspace import BenchmarkWorkspace
from src.models.model_interface import ModelSelectionOption, SDKClient
from src.models.model_manager import ModelManager
from src.models.model_capabilities import discover_model_capabilities_for_provider
from src.models.provider_profiles import CUSTOM_PROVIDER_TYPES, normalize_provider_type
from src.models.tooldefs import helpers as tool_helpers
from src.models.tooldefs.helpers import run_cmd
from src.models.tools import ToolDef, ToolRuntime, initialize_tool_defs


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

        self._start_timestamp = time.monotonic()

        # await self._model_manager.start_all_clients()

        await self._validate_model(config.models.main_model)
        if config.models.subagent_model is not None:
            await self._validate_model(config.models.subagent_model)

        benchmark_dir = self._resolve_workspace(config)
        self._initialize_controller_state(config, benchmark_dir)
        using_predefined_task = bool(config.task.task_id)
        if using_predefined_task:
            task_loader = PredefinedTaskLoader()
            predefined_task = task_loader.resolve(task_id=config.task.task_id)
            PredefinedTaskLoader.materialize(
                workspace=benchmark_dir,
                task=predefined_task,
                verification_method=config.task.verification_method,
            )

        def _bench_log_write(text: str) -> None:
            view.add_log_entry(text.rstrip("\n"))
            log_path = benchmark_dir / "benchmark.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(text)
                if not text.endswith("\n"):
                    handle.write("\n")

        self._model_manager.set_logger(_bench_log_write)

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
        # look into this
        provider_type = normalize_provider_type(getattr(model.provider, "type", "copilot"))
        if provider_type in CUSTOM_PROVIDER_TYPES:
            if not model.model_name:
                raise RuntimeError(
                    f"Provider '{model.provider.provider_id}' does not configure a model."
                )
            return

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
            awaitable_outcome = self.run_sequential_benchmark(config, workspace, view)
        else:
            awaitable_outcome = self.run_continuous_benchmark(config, workspace, view)
        outcome = await awaitable_outcome
        view.set_benchmark_outcome(outcome)
        view.session_error = outcome.session_error
        view.completed = True
        view.is_active = False
        self._play_completion_sound(outcome.session_error is None)
        if not (workspace / "metrics").exists():
            (workspace / "metrics").mkdir(parents=True, exist_ok=True)
        outcome.save_as_json(workspace / "metrics/outcome.json")

        # Calculate and persist V1 benchmark metrics
        await self._persist_v1_benchmark_metrics(config, workspace, outcome)

        return outcome

    async def _persist_v1_benchmark_metrics(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        outcome: BenchmarkSessionOutcome,
    ) -> None:
        """Calculate V1 benchmark metrics from the session outcome and save to results/metrics.json."""
        from src.benchmark.scoring.metrics import V1BenchmarkMetricsCalculator

        try:
            await V1BenchmarkMetricsCalculator.calculate_and_save(
                workspace=workspace,
            )
        except Exception as exc:
            view = self._active_view
            if view is not None:
                view.add_log_entry(f"[metrics] Failed to calculate V1 metrics: {exc}")
            else:
                raise

    async def run_continuous_benchmark(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:

        tool_names = self._method_tool_names(
            config.task.task_type.value,
            workspace,
            BenchmarkTurnType.CONTINUOUS,
        )

        return await self._run_single_controller_session(
            config,
            workspace,
            view,
            turn_type=BenchmarkTurnType.CONTINUOUS,
            pipeline=self._pipeline,
            tool_names=tool_names,
        )

    async def run_sequential_benchmark(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
    ) -> BenchmarkSessionOutcome:
        bridge = self._stream_bridge(config, view)
        view.add_log_entry("[session] Sequential mode selected; starting one session per stage.")

        prewarm_output = self._prewarm_output_handler(bridge, view, workspace)
        prewarm_task = self._start_verification_workspace_prewarm(
            workspace,
            config.task.verification_method,
            prewarm_output,
        )

        def timeout_exceeded() -> bool:
            elapsed = time.monotonic() - self._start_timestamp
            return elapsed >= 2400  # 40 minutes, arbitrary timeout to prevent infinite loops in sequential stages

        try:
            pipeline = self._pipeline
            aggregate = BenchmarkSessionOutcome(pipeline_record=[])
            handoff_context = "No previous stage context yet."

            number_of_pipeline_stages = pipeline.get_total_steps()

            retries_for_current_step = 0

            pipeline_complete = False

            while not pipeline_complete:
                if timeout_exceeded():
                    view.add_log_entry(
                        "[session] Benchmark session has exceeded the time limit of 40 minutes; aborting remaining stages."
                    )
                    break

                current_pipeline_step = pipeline.get_current_step_index()

                if current_pipeline_step >= (number_of_pipeline_stages - 1):
                    view.add_log_entry(
                        f"[session] Current pipeline step {current_pipeline_step + 1} is the last step; "
                        "running final verification session."
                    )
                    pipeline_complete = True

                self._model_manager.set_pipeline(pipeline)
                prompt = self._sequential_stage_prompt(
                    pipeline, current_pipeline_step, handoff_context
                )
                view.add_log_entry(
                    f"[session] Sequential stage {current_pipeline_step + 1}/{pipeline.get_total_steps()}: "
                    f"{pipeline.current_step().stage_name}"
                )

                self._available_tools = initialize_tool_defs()

                tool_names = self._method_tool_names(
                    config.task.task_type.value,
                    workspace,
                    BenchmarkTurnType.SEQUENTIAL,
                    stage_index=current_pipeline_step,
                )

                tool_names.update({
                    "get_task_summary",
                    "task_handoff_summary",
                    "list_previous_task_summaries",
                })

                outcome = await self._run_single_controller_session(
                    config,
                    workspace,
                    view,
                    pipeline=pipeline,
                    turn_type=BenchmarkTurnType.SEQUENTIAL,
                    user_prompt_override=prompt,
                    prepare_workspace=False,
                    tool_names=tool_names
                )

                aggregate.pipeline_record += outcome.pipeline_record
                aggregate.input_tokens += outcome.input_tokens
                aggregate.output_tokens += outcome.output_tokens
                aggregate.llm_turn_elapsed_seconds += outcome.llm_turn_elapsed_seconds

                if outcome.session_error:
                    aggregate.session_error = outcome.session_error
                    return aggregate

                handoff_context = self._sequential_handoff_context(pipeline, current_pipeline_step)

                if pipeline.current_stage_passed:
                    pipeline.change_task(1)

                if pipeline.get_current_step_index() <= current_pipeline_step:
                    view.add_log_entry(
                        f"[session] Stage {current_pipeline_step + 1} did not pass verification, "
                        "repeating stage with same task."
                    )
                    # Increment the retry counter since we need to re-attempt this stage
                    retries_for_current_step += 1
                else:
                    # Since we advanced to a new task, reset the retry counter
                    retries_for_current_step = 0

                if retries_for_current_step > config.max_retries:
                    view.add_log_entry(
                        f"[session] Stage {current_pipeline_step + 1} has failed verification after "
                        f"{retries_for_current_step} attempts, aborting benchmark."
                    )
                    break

            return aggregate
        finally:
            await self._stop_prewarm_task(prewarm_task, prewarm_output)

    def _extract_subagent_configuration_from_benchmark_configuration(
        self,
        config: BenchmarkConfiguration,
    ) -> ModelConfiguration:
        """Extract the subagent configuration from a BenchmarkConfiguration, falling back to the main model configuration
        if a subagent profile is not defined"""
        if config.models.subagent_model is not None:
            return config.models.subagent_model
        return config.models.main_model

    async def _run_single_controller_session(
        self,
        config: BenchmarkConfiguration,
        workspace: Path,
        view: BenchmarkView,
        pipeline: Pipeline,
        turn_type: BenchmarkTurnType,
        tool_names: set[str],
        user_prompt_override: Optional[str] = None,
        prepare_workspace: Optional[bool] = True,
    ) -> BenchmarkSessionOutcome:
        workspace_mgr = BenchmarkWorkspace(base_dir=workspace.parent)
        bridge = self._stream_bridge(config, view)
        pipeline_mode = config.task.task_type.value
        verification_method = config.task.verification_method

        stage_index = pipeline.get_current_step_index()

        system_prompt: str = pipeline.get_system_prompt(turn_type=turn_type)
        
        self._model_manager.set_pipeline(pipeline)
        
        bridge.on_pipeline_initialized(pipeline)

        enabled_skills = self._get_enabled_skills_for_task(config.task)
        skill_directories = benchmark_skill_directories(enabled_skills)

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

        def _bench_log_line(line: str) -> None:
            _bench_log_write(line if line.endswith("\n") else f"{line}\n")

        def _bench_event_log(event: object) -> None:
            write_benchmark_session_trace(_bench_log_line, event)

        main_model = config.models.main_model
        model_capabilities = discover_model_capabilities_for_provider(
            main_model.provider,
            main_model.model_name,
        )


        _bench_log_write(f"=== Benchmark started: {workspace.name} ({pipeline_mode}) ===\n")
        _bench_log_write(f"Workspace: {workspace}\n")
        _bench_log_write(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        _bench_log_write(f"Provider: {main_model.provider.provider_id}\n")
        _bench_log_write(f"Model: {main_model.model_name}\n")
        _bench_log_write(f"Reasoning effort: {main_model.reasoning_effort}\n")
        _bench_log_write(f"System prompt:\n```md\n{system_prompt}\n```\n\n")
        user_prompt = user_prompt_override if user_prompt_override is not None else pipeline.get_user_prompt()
        _bench_log_write(f"User prompt:\n```md\n{user_prompt}\n```\n\n")

        prewarm_output: Callable[[str], None] | None = None
        prewarm_task: asyncio.Task[None] | None = None
        if prepare_workspace:
            prewarm_output = self._prewarm_output_handler(bridge, view, workspace)
            prewarm_task = self._start_verification_workspace_prewarm(
                workspace,
                verification_method,
                prewarm_output,
            )

        subagent_model = self._extract_subagent_configuration_from_benchmark_configuration(config)
        

        specialist_factory = SpecialistRunnerFactory(
            client=subagent_model.client_id,
            model_manager=self._model_manager,
            model_id=subagent_model.model_name,
            reasoning=subagent_model.reasoning_effort,
            provider_id=subagent_model.provider.provider_id,
            provider_config=subagent_model.provider,
            bench_log=_bench_log_line,
            workspace=workspace,
            event_log=_bench_event_log,
            skill_directories=skill_directories,
            skill_names=list(enabled_skills),
            logger=_bench_log_line,
            subagent_log_factory=bridge.subagent_output_handler,
        )

        specialist: SpecialistRunner = specialist_factory.build_runner()

        try:
            outcome = await run_benchmark_session(
                modelManager=self._model_manager,
                sdk=main_model.client_id,
                task_configuration=config.task,
                model_configuration=main_model,
                workspace=workspace,
                workspace_mgr=workspace_mgr,
                reasoning=main_model.reasoning_effort,
                task_definition_id=config.task.task_id,
                specialist_runner=specialist,
                system_prompt=system_prompt,
                on_tool_output=_tool_line,
                stream_bridge=bridge,
                running_started_at=time.monotonic(),
                bench_log_write=_bench_log_write,
                model_capabilities=model_capabilities,
                tool_names=tool_names,
                use_native_custom_agents=False,
                retry_prompt_factory=self._retry_prompt,
                pipeline_state=pipeline,
                turn_type=config.task.turn_type,
                user_prompt_override=user_prompt_override,
                enable_mcp_servers=enable_mcp_servers,
                skill_directories=skill_directories,
                skill_names=enabled_skills,
                custom_agent_names=custom_agent_names,
            )
            self._pipeline = pipeline
            return outcome
        finally:
            await self._stop_prewarm_task(prewarm_task, prewarm_output)

    def _get_enabled_skills_for_task(self, task: TaskConfiguration) -> set[str]:
        skills: list[str] = []
        match task.turn_type:
            case BenchmarkTurnType.CONTINUOUS:
                for index in range(self._pipeline.get_total_steps()):
                    skills_for_task = self._pipeline.get_step(index).skills
                    skills += skills_for_task
            case BenchmarkTurnType.SEQUENTIAL:
                skills_for_task = self._pipeline.current_step().skills
                skills += skills_for_task

        return set(skills)

    def _stream_bridge(
        self,
        config: BenchmarkConfiguration,
        view: BenchmarkView,
    ) -> BenchmarkSessionBridge:
        if isinstance(config.stream_bridge, BenchmarkSessionBridge):
            return config.stream_bridge
        return HeadlessBenchmarkBridge(on_visible=lambda text: view.publish("stream", text))

    def _prewarm_output_handler(
        self,
        bridge: BenchmarkSessionBridge,
        view: BenchmarkView,
        workspace: Path,
    ) -> Callable[[str], None]:
        bridge_output = bridge.background_output_handler("Verification prewarm")

        def _line(line: str) -> None:
            cleaned = line.rstrip("\n")
            view.publish("tool_output", cleaned)
            view.add_log_entry(cleaned)
            log_path = workspace / "benchmark.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(cleaned)
                handle.write("\n")
            bridge_output(cleaned)

        return _line

    def _start_verification_workspace_prewarm(
        self,
        workspace: Path,
        verification_method: str,
        on_output: Callable[[str], None],
    ) -> asyncio.Task[None] | None:
        if verification_method == "hax":
            on_output(
                "Hax mode: starting Lean package prewarm in the background; "
                "agent session startup will continue immediately."
            )
            return asyncio.create_task(
                self._run_prewarm_safely(
                    "Hax mode",
                    lambda: verification_prewarm.run_hax_prewarm(on_output),
                    on_output,
                ),
                name=f"hax-prewarm:{workspace.name}",
            )
        if verification_method != "aeneas":
            return None

        try:
            ensure_aeneas_mcp_project_shell(workspace)
        except Exception as exc:
            on_output(f"Aeneas mode: failed to create Lean project shell for MCP tools: {exc}")
            return None

        on_output(
            "Aeneas mode: starting Charon/Aeneas and Lake prewarm in the background; "
            "agent session startup will continue immediately."
        )
        return asyncio.create_task(
            self._run_prewarm_safely(
                "Aeneas mode",
                lambda: verification_prewarm.run_aeneas_prewarm(workspace, on_output),
                on_output,
            ),
            name=f"aeneas-prewarm:{workspace.name}",
        )

    @staticmethod
    async def _run_prewarm_safely(
        label: str,
        work_factory: Callable[[], Awaitable[None]],
        on_output: Callable[[str], None],
    ) -> None:
        try:
            await work_factory()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            on_output(f"{label}: background prewarm failed: {exc}")

    @staticmethod
    async def _stop_prewarm_task(
        task: asyncio.Task[None] | None,
        on_output: Callable[[str], None] | None,
    ) -> None:
        if task is None:
            return
        if task.done():
            try:
                await task
            except asyncio.CancelledError:
                pass
            return
        if on_output is not None:
            on_output(
                "Verification prewarm: benchmark session ended before prewarm completed; stopping it."
            )
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return

    def _method_tool_names(
        self,
        pipeline_mode: str,
        workspace: Path,
        turn_type: BenchmarkTurnType,
        stage_index: int | None = None,
    ) -> set[str]:
        pipeline = Pipeline.load(pipeline_mode, workspace_root=workspace, turn_type=turn_type)
        names: set[str] = {
            "read_file",
            "list_files",
            "list_tasks",
            "get_current_task_description",
        }
        
        names.update({"advance_to_next_task", "return_to_previous_task"})

        if stage_index is not None:
            step = pipeline.steps[stage_index]
            names.update(step.tools)
            if step.goal and step.goal != "NONE":
                names.add(step.goal)
            return names
        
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
        return {name for name in step.skills if name}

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

    # TODO: move this to prompt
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
        stage_name = pipeline.steps[step_index].stage_name
        lines = [f"Completed stage: {stage_name}"]

        recent_records = list(pipeline.log)
        if recent_records:
            lines.append("Recent tool results:")
            for record in recent_records:
                tail = ""
                if record.advanced:
                    tail = f" advanced next={record.next_stage}"
                elif record.reason:
                    tail = f" reason={record.reason}"
                lines.append(
                    f"- {record.stage}: {record.tool_name} exit={record.exit_code}{tail}"
                )
        else:
            lines.append("Recent tool results: none")

        prompt_text = "\n".join(lines)

        tasks = pipeline.list_previous_task_summaries_full(0)[0]

        if tasks != "":
            summary_instruction = "Previous tasks completed in this pipeline:\n"
            prompt_text += "\n" + summary_instruction + tasks

        return prompt_text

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

    # TODO: Move this to prompt.py?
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
