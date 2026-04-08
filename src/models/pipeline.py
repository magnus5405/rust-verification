"""Pipeline definitions and runtime state for benchmark verification workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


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
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float | None = None


@dataclass(frozen=True)
class PipelineStep:
    """Declarative step metadata loaded from a pipeline YAML file."""

    stage_name: str
    title: str
    prompts: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    allowed_paths: tuple[str, ...] = ()
    allowed_files: tuple[str, ...] = ()

    def allows_tool(self, tool_name: str) -> bool:
        """Return whether *tool_name* is enabled for this step."""
        return tool_name in self.tools

    def allows_write_path(self, path: str) -> bool:
        """Return whether a workspace-relative write path is allowed."""
        return any(
            _path_matches_allowed_entry(path, entry)
            for entry in (*self.allowed_paths, *self.allowed_files)
        )


@dataclass
class Pipeline:
    """Runtime pipeline state plus the YAML-defined workflow description."""

    name: str = "rust_code"
    workspace_root: Path = Path(".")
    steps: tuple[PipelineStep, ...] = ()
    build_passed: bool = False
    tests_passed: bool = False
    hax_passed: bool = False
    lake_passed: bool = False
    tests_subagent_ran: bool = False
    unit_tests_subagent_ran: bool = False
    prop_tests_subagent_ran: bool = False
    hax_subagent_ran: bool = False
    tests_present_once: bool = False
    tests_passed_once: bool = False
    hax_annotations_present_once: bool = False
    log: list[PipelineStageRecord] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.workspace_root = self.workspace_root.resolve()

    @property
    def step_map(self) -> dict[str, PipelineStep]:
        """Return the configured steps keyed by stage name."""
        return {step.stage_name: step for step in self.steps}

    def current_stage_name(self) -> str:
        """Return the current active stage name inferred from runtime flags."""
        if self.name == "verina":
            if self.lake_passed:
                return "completed"
            return "build"

        if self.lake_passed:
            return "completed"
        if self.hax_passed:
            return "lean_verification"
        if self.tests_passed_once and self.hax_annotations_present_once:
            return "hax_translation"
        if self.tests_passed_once and not self.hax_annotations_present_once:
            return "hax_annotation"
        if self.build_passed:
            return "testing"
        return "build"

    def current_step(self) -> PipelineStep:
        """Return the configured step for the current active stage."""
        stage_name = self.current_stage_name()
        step = self.step_map.get(stage_name)
        if step is not None:
            return step
        if self.steps:
            return self.steps[0]
        return PipelineStep(stage_name=stage_name, title=stage_name.replace("_", " ").title())

    def allows_tool(self, tool_name: str) -> bool:
        """Return whether *tool_name* is permitted in the current stage."""
        return self.current_step().allows_tool(tool_name)

    def resolve_workspace_path(self, relative_path: str) -> Path:
        """Resolve a workspace-relative path and reject traversal outside the workspace."""
        candidate = Path(relative_path)
        resolved = (candidate if candidate.is_absolute() else self.workspace_root / candidate).resolve(
            strict=False
        )
        resolved.relative_to(self.workspace_root)
        return resolved

    def allows_write_path(self, relative_path: str) -> bool:
        """Return whether the current stage permits writing to *relative_path*."""
        normalized = _normalize_relative_path(relative_path)
        try:
            self.resolve_workspace_path(normalized)
        except (ValueError, RuntimeError):
            return False
        return self.current_step().allows_write_path(normalized)

    def on_src_written(self) -> None:
        """Source code changed - rebuild/retranslate required for this snapshot."""
        self.build_passed = False
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def on_tests_written(self) -> None:
        """Test files changed - retest required for the current snapshot."""
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def note_tests_present(self) -> None:
        """Unlock the first cargo_test prerequisite for the rest of the run."""
        self.tests_present_once = True

    def note_tests_passed(self) -> None:
        """Record that cargo_test has succeeded at least once in this run."""
        self.tests_passed = True
        self.tests_passed_once = True

    def note_hax_annotations_present(self) -> None:
        """Unlock the first cargo_hax_into_lean prerequisite for the rest of the run."""
        self.hax_annotations_present_once = True

    def record(
        self,
        stage: str,
        exit_code: int,
        stdout: str,
        stderr: str,
        duration_seconds: float | None = None,
    ) -> None:
        self.log.append(
            PipelineStageRecord(
                stage=stage,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_seconds=duration_seconds,
            )
        )

    def summary(self) -> dict[str, Any]:
        """Return a JSON-safe summary of stage pass/fail status."""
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
                    "exit_code": record.exit_code,
                    **(
                        {"duration_seconds": record.duration_seconds}
                        if record.duration_seconds is not None
                        else {}
                    ),
                }
                for record in self.log
            ],
        }

    @classmethod
    def from_yaml(cls, definition_path: Path, workspace_root: Path) -> "Pipeline":
        """Construct a pipeline from a YAML definition file."""
        raw = yaml.safe_load(definition_path.read_text(encoding="utf-8")) or {}
        steps_raw = raw.get("steps") or []
        steps: list[PipelineStep] = []
        for index, row in enumerate(steps_raw, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"Invalid step #{index} in {definition_path}: expected mapping")
            prompts = row.get("prompts") or []
            if isinstance(prompts, str):
                prompts = [prompts]
            tools = tuple(str(item) for item in (row.get("tools") or []))
            skills = tuple(str(item) for item in (row.get("skills") or []))
            allowed_paths = tuple(str(item) for item in (row.get("allowed_paths") or []))
            allowed_files = tuple(str(item) for item in (row.get("allowed_files") or []))
            stage_name = str(row.get("stage_name") or row.get("name") or f"step_{index}")
            title = str(row.get("title") or stage_name.replace("_", " ").title())
            steps.append(
                PipelineStep(
                    stage_name=stage_name,
                    title=title,
                    prompts=tuple(str(item) for item in prompts),
                    tools=tools,
                    skills=skills,
                    allowed_paths=allowed_paths,
                    allowed_files=allowed_files,
                )
            )

        name = str(raw.get("name") or definition_path.stem)
        return cls(name=name, workspace_root=workspace_root, steps=tuple(steps))

    @classmethod
    def load(
        cls,
        name: str,
        workspace_root: Path,
        definitions_dir: Path | None = None,
    ) -> "Pipeline":
        """Load a named pipeline definition from the repository YAML files."""
        base_dir = definitions_dir or Path(__file__).resolve().parent / "pipelines"
        definition_path = base_dir / f"{name}.yaml"
        if not definition_path.is_file():
            raise FileNotFoundError(f"Pipeline definition not found: {definition_path}")
        return cls.from_yaml(definition_path, workspace_root=workspace_root)

    def write_targets(self) -> tuple[str, ...]:
        """Return the current stage's explicit write targets for convenience."""
        step = self.current_step()
        return (*step.allowed_paths, *step.allowed_files)


PipelineState = Pipeline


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
    "PipelineStageRecord",
    "PipelineState",
    "PipelineStep",
    "load_pipeline_prompt_steps",
]