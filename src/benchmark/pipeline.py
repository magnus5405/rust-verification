"""Pipeline definitions and runtime state for benchmark verification workflows."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import yaml

from src.benchmark.instructions.prompt import construct_stage_summary_list, construct_system_prompt, construct_user_prompt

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
    stdout: str
    stderr: str
    duration_seconds: float | None = None


@dataclass(frozen=True)
class PipelineStep:
    """Declarative step metadata loaded from a pipeline YAML file."""

    stage_name: str = ""
    title: str = ""
    prompt: str = ""
    tools: tuple[str] = ("",)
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
        tools: tuple[str] | list[str],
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
    current_stage_passed: bool = False
    workspace_root: Path = Path(".")
    steps: list[PipelineStep] = []
    active_step: int = 0
    log: list[PipelineStageRecord] = []

    def __init__(
        self,
        name: str = "rust_code",
        workspace_root: Path = Path("."),
        pipeline_steps: list[PipelineStep] | None = None,
    ) -> None:
        self.name = name
        self.workspace_root = workspace_root.resolve()
        self.steps = list(pipeline_steps or [])
        self.active_step = 0
        self.log = []
        self.logger = lambda message: None
        self._summary_state = {name: False for name in _SUMMARY_FLAG_NAMES}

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
        if 0 <= self.active_step < len(self.steps):
            return self.steps[self.active_step].stage_name
        return ""

    def get_workspace(self) -> Path:
        """Return the pipeline's workspace root directory."""
        return self.workspace_root

    def current_step(self) -> PipelineStep:
        """Return the configured step for the current active stage."""
        if 0 <= self.active_step < len(self.steps):
            return self.steps[self.active_step]
        raise IndexError(
            f"Active step index {self.active_step} is out of range for pipeline '{self.name}'"
        )

    def get_current_task_description(self) -> str:
        """Return the current stage's prompt as the task description."""
        return self.current_step().prompt

    def get_current_step_index(self) -> int:
        """Return the current active step index."""
        return self.active_step

    def get_step_descriptions(self) -> list[str]:
        """Return the list of stage descriptions for this pipeline."""
        return [step.prompt for step in self.steps]

    def get_total_steps(self) -> int:
        """Return the total number of steps in this pipeline."""
        return len(self.steps)

    def current_allowed_tools(self) -> list[str]:
        """Return the list of tools allowed in the current stage."""
        return list(self.current_step().tools)

    def allows_tool(self, tool_name: str) -> bool:
        """Return whether *tool_name* is permitted in the current stage."""
        return self.current_step().allows_tool(tool_name)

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
        self.active_step += relative_step_index
        if self._current_goal() == "NONE":
            self.current_stage_passed = True
        else:
            self.current_stage_passed = False


    def record(
        self,
        tool_name: str,
        exit_code: int,
        stdout: str,
        stderr: str,
        duration_seconds: float | None = None,
    ) -> None:
        current_stage = self.current_stage_name() or tool_name
        goal_tool = ""
        advanced = False
        reason = ""
        self.log.append(
            PipelineStageRecord(
                stage=current_stage,
                tool_name=tool_name,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_seconds=duration_seconds,
            )
        )

        if exit_code != 0:
            reason = "nonzero_exit"
        elif not (0 <= self.active_step < len(self.steps)):
            reason = "invalid_active_step"
        else:
            goal_tool = self._current_goal()
            if goal_tool and tool_name == goal_tool and self.active_step < len(self.steps) - 1:
                self.current_stage_passed = True
                reason = "goal_completed_advanced"
            elif goal_tool and tool_name == goal_tool:
                reason = "goal_completed_terminal"
            elif goal_tool:
                reason = "goal_not_matched"
            else:
                reason = "no_goal_configured"

        self.logger(
            "Pipeline record "
            f"stage={current_stage} tool={tool_name} exit_code={exit_code} "
            f"goal={goal_tool or '<none>'} advanced={advanced} "
            f"next_stage={self.current_stage_name() or '<none>'} reason={reason}"
        )

        if self.current_stage_passed and tool_name == "advance_to_next_task":
            self.change_task(1)

        if tool_name == "return_to_previous_task" and self.active_step > 0:
            self.change_task(-1)

        success = exit_code == 0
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
            self.on_tests_written()
            self.tests_subagent_ran = True
            self.unit_tests_subagent_ran = True
            self.prop_tests_subagent_ran = True
            self.tests_present_once = True
        elif tool_name == "subagent_write_rust_tests":
            self.on_tests_written()
            self.tests_subagent_ran = True
            self.unit_tests_subagent_ran = True
            self.tests_present_once = True
        elif tool_name == "subagent_write_rust_property_tests":
            self.on_tests_written()
            self.tests_subagent_ran = True
            self.prop_tests_subagent_ran = True
            self.tests_present_once = True
        elif tool_name == "subagent_add_hax_annotations":
            self.on_src_written()
            self.hax_subagent_ran = True
            if success:
                self.hax_annotations_present_once = True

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

    def get_system_prompt(self) -> str:
        return construct_system_prompt(self.name)
    
    def get_user_prompt(self) -> str:
        return construct_user_prompt(self.name, self.workspace_root)

    @classmethod
    def _from_yaml(cls, name: str, workspace_root: Path) -> Pipeline:
        """Construct a pipeline from a YAML definition file."""
        definition_path = PIPELINE_DIR / f"{name}.yaml"
        if not definition_path.is_file():
            raise FileNotFoundError(f"Pipeline definition not found: {definition_path}")

        raw = yaml.safe_load(definition_path.read_text(encoding="utf-8")) or {}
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

        for index, row in enumerate(steps_raw, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"Invalid step #{index} in {definition_path}: expected mapping")
            
            prompt = task_summary_list[index - 1]

            tools = __safe_read_row(row, "tools")
            skills = __safe_read_row(row, "skills")
            allowed_paths = __safe_read_row(row, "allowed_paths")
            allowed_files = __safe_read_row(row, "allowed_files")
            stage_name = str(row.get("stage_name") or row.get("name") or f"step_{index}")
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
        return cls(name=name, workspace_root=workspace_root, pipeline_steps=steps)

    @classmethod
    def load(cls, name: str, workspace_root: Path) -> "Pipeline":
        """Load a named pipeline definition from the repository YAML files."""
        return cls._from_yaml(name, workspace_root=workspace_root)

    def write_targets(self) -> tuple[str, ...]:
        """Return the current stage's explicit write targets for convenience."""
        step = self.current_step()
        return (*step.allowed_paths, *step.allowed_files)


def load_pipeline_prompt_steps(definitions_dir: Path | None = None) -> dict[str, list[str]]:
    """Load prompt text for each pipeline from the YAML definitions."""
    base_dir = definitions_dir or Path(__file__).resolve().parent / "pipelines"
    prompts_by_mode: dict[str, list[str]] = {}
    if not base_dir.is_dir():
        return prompts_by_mode

    for definition_path in sorted(base_dir.glob("*.yaml")):
        raw = yaml.safe_load(definition_path.read_text(encoding="utf-8")) or {}
        name = str(raw.get("name") or definition_path.stem)
        steps_raw = raw.get("steps") or []
        prompts: list[str] = []
        for row in steps_raw:
            if not isinstance(row, dict):
                continue
            row_prompts = row.get("prompts") or []
            if isinstance(row_prompts, str):
                row_prompts = [row_prompts]
            prompts.extend(str(item) for item in row_prompts)
        prompts_by_mode[name] = prompts

    return prompts_by_mode


__all__ = [
    "Pipeline",
    "PipelineStep",
]
