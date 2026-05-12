"""Pipeline definitions and runtime state for benchmark verification workflows."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Any, Callable

import yaml

from src.benchmark.instructions.prompt import construct_stage_summary_list, construct_system_prompt, construct_user_prompt
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType

PIPELINE_DIR: Path = Path(__file__).resolve().parent / "pipelines"
_SUMMARY_FLAG_NAMES = (
    "build_passed",
    "tests_passed",
    "hax_passed",
    "lake_passed",
    "tests_subagent_ran",
    "unit_tests_subagent_ran",
    "prop_tests_subagent_ran",
    "hax_subagent_ran",
    "tests_present_once",
    "tests_passed_once",
    "hax_annotations_present_once",
)


def _normalize_relative_path(path: str) -> str:
    """Normalize a workspace-relative path for permission checks."""
    return path.strip().replace("\\", "/").lstrip("./")


def _path_matches_allowed_entry(path: str, allowed_entry: str) -> bool:
    """Return True when *path* matches a configured allowed path or file entry."""
    normalized_path = _normalize_relative_path(path)
    normalized_entry = _normalize_relative_path(allowed_entry).rstrip("/")
    if not normalized_entry:
        return False
    return normalized_path == normalized_entry or normalized_path.startswith(f"{normalized_entry}/")


@dataclass(frozen=True)
class PipelineStageRecord:
    """A single recorded stage execution."""

    stage: str
    tool_name: str
    exit_code: int
    timestamp_milliseconds: int
    stdout: str
    stderr: str
    duration_seconds: float | None = None


@dataclass(frozen=True)
class PipelineRecordOutcome:
    """Pipeline state transition caused by a recorded tool execution."""

    stage: str
    tool_name: str
    exit_code: int
    goal: str
    advanced: bool
    next_stage: str
    reason: str
    duration_seconds: float
    timestamp_milliseconds: int

    def as_dict(self) -> dict[str, Any]:
        message = ""
        if self.advanced:
            message = (
                f"Pipeline automatically advanced to stage '{self.next_stage}'. "
                "Continue with the current task; do not call advance_to_next_task "
                "for the stage that just completed."
            )
        elif self.reason == "already_advanced_by_goal":
            message = (
                f"Pipeline is already at stage '{self.next_stage}' because the previous "
                "successful tool advanced it. Continue with the current task."
            )
        return {
            "stage": self.stage,
            "tool_name": self.tool_name,
            "exit_code": self.exit_code,
            "goal": self.goal or None,
            "advanced": self.advanced,
            "next_stage": self.next_stage,
            "reason": self.reason,
            "message": message,
        }


@dataclass(frozen=True)
class PipelineStep:
    """Declarative step metadata loaded from a pipeline YAML file."""

    tools: list[str]
    stage_name: str = ""
    title: str = ""
    prompt: str = ""
    skills: tuple[str] = ("",)
    # Allowed relative paths for the current pipeline stage.
    allowed_paths: tuple[str] = ("",)
    allowed_files: tuple[str] = ("",)
    goal: str = ""

    def __init__(
        self,
        stage_name: str,
        title: str,
        prompt: str,
        tools: list[str],
        skills: tuple[str] | list[str],
        allowed_paths: tuple[str] | list[str],
        allowed_files: tuple[str] | list[str],
        goal: str,
    ) -> None:
        object.__setattr__(self, "stage_name", stage_name)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "prompt", prompt)
        object.__setattr__(self, "tools", tuple(tools))
        object.__setattr__(self, "skills", tuple(skills))
        object.__setattr__(self, "allowed_paths", tuple(allowed_paths))
        object.__setattr__(self, "allowed_files", tuple(allowed_files))
        object.__setattr__(self, "goal", goal)

    def allows_tool(self, tool_name: str) -> bool:
        """Return whether *tool_name* is enabled for this step."""
        return tool_name in self.tools

    def allows_write_path(self, path: str) -> bool:
        """Return whether a workspace-relative write path is allowed."""
        return any(
            _path_matches_allowed_entry(path, entry)
            for entry in (*self.allowed_paths, *self.allowed_files)
        )


class Pipeline:
    """This object tracks the steps and state of a verification pipeline run."""    
    name: str
    logger: Callable[[str], None]
    current_stage_passed: bool = False
    turn_type: BenchmarkTurnType
    workspace_root: Path = Path(".")
    steps: list[PipelineStep] = []
    _active_step: int = 0
    log: list[PipelineStageRecord] = []
    task_log: list[tuple[str, str]] = []  # List of (task name, task summary) tuples, ordered from oldest to newest.
    

    def __init__(
        self,
        name: str,
        workspace_root: Path,
        turn_type: BenchmarkTurnType,
        pipeline_steps: list[PipelineStep],
        current_stage_passed: bool = False,
        
    ) -> None:
        self.name = name
        self.workspace_root = workspace_root.resolve()
        self.turn_type = turn_type
        self.steps = list(pipeline_steps or [])
        self._active_step = 0
        self.log = []
        self.logger = lambda message: None
        self._summary_state = {name: False for name in _SUMMARY_FLAG_NAMES}
        self._ignore_next_manual_advance = False

    def __post_init__(self) -> None:
        self.workspace_root = self.workspace_root.resolve()

    def __getattr__(self, name: str) -> Any:
        if name in _SUMMARY_FLAG_NAMES:
            return self._summary_state[name]
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _SUMMARY_FLAG_NAMES and "_summary_state" in self.__dict__:
            self._summary_state[name] = bool(value)
            return
        super().__setattr__(name, value)

    def set_logger(self, logger: Callable[[str], None]) -> None:
        """Set a logger function to receive pipeline log messages."""
        self.logger = logger

    def current_stage_name(self) -> str:
        """Return the current active stage name."""
        if 0 <= self._active_step < len(self.steps):
            return self.steps[self._active_step].stage_name
        return ""

    def get_workspace(self) -> Path:
        """Return the pipeline's workspace root directory."""
        return self.workspace_root

    def current_step(self) -> PipelineStep:
        """Return the configured step for the current active stage."""
        if 0 <= self._active_step < len(self.steps):
            return self.steps[self._active_step]
        raise IndexError(
            f"Active step index {self._active_step} is out of range for pipeline '{self.name}'"
        )

    def get_current_task_description(self) -> str:
        """Return the current stage's prompt as the task description."""
        return self.current_step().prompt

    def get_current_step_index(self) -> int:
        """Return the current active step index."""
        return self._active_step

    def get_step_descriptions(self) -> list[str]:
        """Return the list of stage descriptions for this pipeline."""
        return [step.prompt for step in self.steps]

    def get_total_steps(self) -> int:
        """Return the total number of steps in this pipeline."""
        return len(self.steps)

    def current_allowed_tools(self) -> list[str]:
        """Return the list of tools allowed in the current stage."""
        tools = list(self.current_step().tools)
        goal = self._current_goal()
        if goal and goal != "NONE" and goal not in tools:
            tools.append(goal)
        return tools

    def allows_tool(self, tool_name: str) -> bool:
        """Return whether *tool_name* is permitted in the current stage."""
        return tool_name in self.current_allowed_tools()

    def _current_goal(self) -> str:
        """Return the current stage's goal string, if configured."""
        return self.current_step().goal

    def _resolve_workspace_path(self, relative_path: str) -> Path:
        """Resolve a workspace-relative path and reject traversal outside the workspace."""
        candidate = Path(relative_path)
        resolved = (
            candidate if candidate.is_absolute() else self.workspace_root / candidate
        ).resolve(strict=False)
        resolved.relative_to(self.workspace_root)
        return resolved

    def allows_write_path(self, relative_path: str) -> bool:
        """Return whether the current stage permits writing to *relative_path*."""
        normalized = _normalize_relative_path(relative_path)
        try:
            self._resolve_workspace_path(normalized)
        except (ValueError, RuntimeError):
            return False
        return self.current_step().allows_write_path(normalized)

    def change_task(self, relative_step_index: int) -> None:
        self._active_step += relative_step_index
        self.current_stage_passed = False

    def _has_configured_goal(self) -> bool:
        goal_tool = self.current_step().goal
        task_has_goal: bool = goal_tool != "NONE"
        return task_has_goal

    def _apply_tool_summary(self, tool_name: str, success: bool) -> None:
        if tool_name == "cargo_build":
            self.build_passed = success
        elif tool_name == "cargo_test":
            self.tests_passed = success
            self.tests_present_once = True
            if success:
                self.tests_passed_once = True
        elif tool_name == "cargo_hax_into_lean":
            self.hax_passed = success
        elif tool_name == "lake_build":
            self.lake_passed = success
        elif tool_name == "subagent_generate_rust_tests":
            self.tests_subagent_ran = True
            self.unit_tests_subagent_ran = True
            self.prop_tests_subagent_ran = True
            if success:
                self.on_tests_written()
                self.tests_present_once = True
        elif tool_name == "subagent_write_rust_tests":
            self.tests_subagent_ran = True
            self.unit_tests_subagent_ran = True
            if success:
                self.on_tests_written()
                self.tests_present_once = True
        elif tool_name == "subagent_write_rust_property_tests":
            self.tests_subagent_ran = True
            self.prop_tests_subagent_ran = True
            if success:
                self.on_tests_written()
                self.tests_present_once = True
        elif tool_name == "subagent_add_hax_annotations":
            self.hax_subagent_ran = True
            if success:
                self.on_src_written()
                self.hax_annotations_present_once = True

    def get_timestamp_milliseconds(self) -> int:
        """Get the current timestamp in milliseconds since the epoch."""
        return int(time() * 1000)

    def _make_record_outcome(
        self,
        *,
        current_stage: str,
        tool_name: str,
        exit_code: int,
        goal_tool: str,
        advanced: bool,
        reason: str,
        duration_seconds: float,
        timestamp_milliseconds: int,
    ) -> PipelineRecordOutcome:
        return PipelineRecordOutcome(
            stage=current_stage,
            tool_name=tool_name,
            exit_code=exit_code,
            goal=goal_tool,
            advanced=advanced,
            next_stage=self.current_stage_name() or "<none>",
            reason=reason,
            duration_seconds=duration_seconds,
            timestamp_milliseconds=timestamp_milliseconds,
        )

    def record(
        self,
        tool_name: str,
        exit_code: int,
        stdout: str,
        stderr: str,
        duration_seconds: float,
    ) -> PipelineRecordOutcome:

        timestamp = self.get_timestamp_milliseconds()

        current_stage = self.current_stage_name() or tool_name
        goal_tool = self._current_goal() if 0 <= self._active_step < len(self.steps) else ""
        self.log.append(
            PipelineStageRecord(
                stage=current_stage,
                tool_name=tool_name,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_seconds=duration_seconds,
                timestamp_milliseconds=timestamp,
            )
        )

        success = exit_code == 0
        self._apply_tool_summary(tool_name, success)

        advanced, reason = self._advance_step_check(tool_name, exit_code)

        outcome = self._make_record_outcome(
            current_stage=current_stage,
            tool_name=tool_name,
            exit_code=exit_code,
            goal_tool=goal_tool,
            advanced=advanced,
            reason=reason,
            duration_seconds=duration_seconds,
            timestamp_milliseconds=timestamp,
        )
        self.logger(
            "Pipeline record "
            f"stage={current_stage} tool={tool_name} exit_code={exit_code} "
            f"goal={goal_tool or '<none>'} advanced={advanced} "
            f"next_stage={self.current_stage_name() or '<none>'} reason={reason}"
        )

        if advanced:
            if tool_name == "advance_to_next_task":
                self.logger(f"Advanced to next task: {self.current_stage_name() or '<none>'}")
            else:
                self.logger(
                    "Automatically advanced to next task: "
                    f"{self.current_stage_name() or '<none>'}"
                )

        if tool_name == "return_to_previous_task" and reason == "returned_to_previous":
            self.logger(f"Returned to previous task: {self.current_stage_name() or '<none>'}")
        return outcome

    def _advance_step_check(self, tool_name:str, exit_code:int) -> tuple[bool,str]:
        advanced = False
        reason = "invalid"
        if tool_name == "advance_to_next_task" and self._ignore_next_manual_advance:
            self._ignore_next_manual_advance = False
            advanced = False
            reason = "already_advanced_by_goal"
        elif exit_code != 0:
            advanced = False
            reason = "nonzero_exit"
        elif not (0 <= self._active_step < len(self.steps)):
            advanced = False
            reason = "invalid_active_step"
        elif tool_name == "return_to_previous_task":
            # We called return_to_previous_task, and there is a previous task to return to
            if self._active_step > 0:
                self.change_task(-1)
                self._ignore_next_manual_advance = False
                advanced = True
                reason = "returned_to_previous"
            # We called return_to_previous_task, but there is no previous task to return to
            else:
                advanced = False
                reason = "already_first_stage"
        elif tool_name == "advance_to_next_task":
            # We called advance_to_next_task and no goal is defined
            if not self._has_configured_goal():
                self.change_task(1)
                advanced = True
                reason = "no_goal_configured"
            # We called advance_to_next_task without completing the goal
            elif not self.current_stage_passed:
                advanced = False
                reason = "stage_not_passed"
            # We completed the goal for the current stage and we have not reached the end of our tasks
            elif self._active_step < len(self.steps) - 1:
                self.change_task(1)
                advanced = True
                reason = "manual_advanced"
            # We completed the goal, but we have reached the final stage
            elif self.current_stage_passed:
                advanced = False
                reason = "manual_advance_terminal"
        elif tool_name == self.current_step().goal:
            self.change_task(1)
            advanced = True
            reason = "goal_completed_advanced"
        else:
            advanced = False
            if self._has_configured_goal():
                reason = "goal_not_matched"
            else:
                reason = "no_goal_configured"
        

        return advanced, reason

    def on_src_written(self) -> None:
        """Reset build/test/verification state after source edits."""
        self.build_passed = False
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def on_tests_written(self) -> None:
        """Reset test-dependent verification state after test edits."""
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def summary(self) -> dict[str, Any]:
        """Return the pipeline state in the legacy metrics/test shape."""
        return {
            "build_passed": self.build_passed,
            "tests_passed": self.tests_passed,
            "hax_passed": self.hax_passed,
            "lake_passed": self.lake_passed,
            "tests_subagent_ran": self.tests_subagent_ran,
            "unit_tests_subagent_ran": self.unit_tests_subagent_ran,
            "prop_tests_subagent_ran": self.prop_tests_subagent_ran,
            "hax_subagent_ran": self.hax_subagent_ran,
            "tests_present_once": self.tests_present_once,
            "tests_passed_once": self.tests_passed_once,
            "hax_annotations_present_once": self.hax_annotations_present_once,
            "stages": [
                {
                    "stage": record.stage,
                    "tool_name": record.tool_name,
                    "exit_code": record.exit_code,
                    "stdout": record.stdout,
                    "stderr": record.stderr,
                    "duration_seconds": record.duration_seconds,
                }
                for record in self.log
            ],
        }

    def get_system_prompt(self, turn_type: BenchmarkTurnType | None = None) -> str:
        effective_turn = turn_type if turn_type is not None else self.turn_type
        result = construct_system_prompt(self.name, turn_type=effective_turn)
        if isinstance(result, list):
            if 0 <= self._active_step < len(result):
                return result[self._active_step]
            return result[0] if result else ""
        return result
    
    def get_user_prompt(self) -> str:
        return construct_user_prompt(self.name, self.workspace_root)
    
    def get_previous_task_summary(self, index: int) -> tuple[str, int]:
        """Get a previous task summary by index, where 0 is the most recent summary."""
        if index < len(self.task_log):
            return self.task_log[-1 - index][1], 0  # Return the (task name, summary) tuple at the requested index.
        else:
            return "", 1  # Return an error code if the requested index is out of bounds.
        
    def record_task_handoff_summary(self, task_name: str, summary: str) -> None:
        """Record a task summary to the task log."""
        self.task_log.append((task_name, summary))

    def list_previous_task_summaries(self, amount: int) -> tuple[str, int]:
        """List summaries of previous tasks, ordered from most recent to least recent. If amount is zero, list all previous task summaries. Return an error code if amount is negative."""
        if amount < 0:
            return "", 1
        if amount == 0:
            amount = len(self.task_log)

        task_summaries = self.task_log[-amount:]  # Get the requested number of task summaries, ordered from most recent to least recent.

        return "\n".join(f"{i}: {name}" for i, (name, _) in enumerate(task_summaries)), 0

    def list_previous_task_summaries_full(self, amount: int) -> tuple[str, int]:
        """List summaries of previous task handoffs, ordered from most recent to least recent. If amount is zero, list all previous task handoff summaries. Return an error code if amount is negative."""
        if amount < 0:
            return "", 1
        if amount == 0:
            amount = len(self.task_log)

        handoff_summaries = self.task_log[-amount:]  # Get the requested number of task handoff summaries, ordered from most recent to least recent.

        return "\n".join(f"{i}: {name}: {summary}" for i, (name, summary) in enumerate(handoff_summaries)), 0

    @classmethod
    def _from_yaml(cls, name: str, workspace_root: Path, turn_type: BenchmarkTurnType) -> Pipeline:
        """Construct a pipeline from a YAML definition file."""
        definition_path = PIPELINE_DIR / f"{name}.yaml"
        if not definition_path.is_file():
            raise FileNotFoundError(f"Pipeline definition not found: {definition_path}")

        raw: dict[str, list[dict[str, str]]] = yaml.safe_load(definition_path.read_text(encoding="utf-8")) or {}

        steps_raw: list[dict[str, str]] = raw.get("steps") or []
        steps: list[PipelineStep] = []

        def __safe_read_row(row: dict[str, str], key: str) -> list[str]:
            value: str | list[str] = row.get(key) or []
            if isinstance(value, str):
                return [value]
            return list(value)

        task_summary_list: list[str] = construct_stage_summary_list(name)

        if len(task_summary_list) != len(steps_raw):
            raise ValueError(
                f"Pipeline definition {definition_path} has {len(steps_raw)} steps but expected {len(task_summary_list)} based on prompt construction"
            )

        for index, row in enumerate(steps_raw):
            prompt = task_summary_list[index]

            tools = __safe_read_row(row, "tools")
            skills = __safe_read_row(row, "skills")
            allowed_paths = __safe_read_row(row, "allowed_paths")
            allowed_files = __safe_read_row(row, "allowed_files")
            stage_name = str(row.get("stage_name") or row.get("name") or f"step_{index+1}")
            goal = str(row.get("goal") or "")


            title = str(row.get("title") or stage_name.replace("_", " ").title())
            steps.append(
                PipelineStep(
                    stage_name=stage_name,
                    title=title,
                    prompt=prompt,
                    tools=tools,
                    skills=skills,
                    allowed_paths=allowed_paths,
                    allowed_files=allowed_files,
                    goal=goal,
                )
            )

        name = str(raw.get("name") or definition_path.stem)
        return cls(name=name,
                   workspace_root=workspace_root,
                   pipeline_steps=steps,
                   turn_type=turn_type)

    @classmethod
    def load(cls, name: str, workspace_root: Path, turn_type: BenchmarkTurnType = BenchmarkTurnType.CONTINUOUS) -> "Pipeline":
        """Load a named pipeline definition from the repository YAML files."""
        return cls._from_yaml(name, workspace_root=workspace_root, turn_type=turn_type)

    def write_targets(self) -> tuple[str, ...]:
        """Return the current stage's explicit write targets for convenience."""
        step = self.current_step()
        return (*step.allowed_paths, *step.allowed_files)


__all__ = [
    "Pipeline",
    "PipelineStep",
]
