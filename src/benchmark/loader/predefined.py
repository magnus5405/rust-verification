"""Load and materialize predefined benchmark tasks from the repo ``tasks/`` tree."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import yaml

from src.benchmark.workspace import BenchmarkWorkspace, ensure_benchmark_dev_dependencies

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
TASKS_ROOT = _REPO_ROOT / "examples" / "tasks"

VALID_INPUT_TYPES = frozenset({"rust_code", "natural_language", "cargo_crate"})
VALID_VERIFICATION_METHODS = frozenset({"hax", "aeneas"})


@dataclass(frozen=True)
class PredefinedTask:
    """A task discovered under ``tasks/<category>/<slug>/task.yaml``."""

    task_id: str
    name: str
    input_type: str
    task_dir: Path
    category: str
    slug: str
    rust_input_file: str = "input.rs"
    nl_input_file: str = "input.txt"
    crate_dir: str = "crate"
    tags: List[str] = field(default_factory=list)
    difficulty: Optional[str] = None
    backends: Optional[List[str]] = None
    verification_method: str = "aeneas"


def pipeline_mode_for_input(
    input_type: str,
    verification_method: str = "aeneas",
) -> str:
    """Map input type plus verification method to a pipeline definition name."""
    if input_type == "cargo_crate" and verification_method == "aeneas":
        return "cargo_crate_aeneas"
    base_mode = "rust_code" if input_type in ("rust_code", "cargo_crate") else "natural_language"
    return f"{base_mode}_{verification_method}"


def pipeline_mode_for_predefined(
    task: PredefinedTask,
    verification_method: str | None = None,
) -> str:
    """Map a predefined task to a pipeline definition name."""
    effective_method = verification_method or task.verification_method
    return pipeline_mode_for_input(task.input_type, effective_method)


def _merge_copy_tree(src: Path, dst: Path) -> None:
    """Copy *src* directory contents into *dst*, overwriting existing files."""
    if not src.is_dir():
        raise FileNotFoundError(f"crate_dir is not a directory: {src}")
    for item in src.iterdir():
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


class PredefinedTaskLoader:
    """Scan ``tasks/**/task.yaml`` and materialize tasks into benchmark workspaces."""

    def __init__(self, tasks_root: Optional[Path] = None) -> None:
        self.tasks_root = (tasks_root or TASKS_ROOT).resolve()

    def list_tasks(self) -> List[PredefinedTask]:
        tasks = self._scan_all()
        return sorted(tasks, key=lambda t: (t.category, t.task_id))

    def resolve(self, task_id: str) -> PredefinedTask:
        matches = [t for t in self._scan_all() if t.task_id == task_id]
        if not matches:
            raise FileNotFoundError(f"Predefined task not found: {task_id}")
        if len(matches) > 1:
            paths = ", ".join(str(t.task_dir) for t in matches)
            raise ValueError(f"Duplicate task_id {task_id!r} in: {paths}")
        return matches[0]

    def _scan_all(self) -> List[PredefinedTask]:
        if not self.tasks_root.is_dir():
            return []
        out: List[PredefinedTask] = []
        for task_yaml in sorted(self.tasks_root.rglob("task.yaml")):
            task_dir = task_yaml.parent
            rel = task_dir.relative_to(self.tasks_root)
            parts = rel.parts
            if len(parts) < 2:
                continue
            category, slug = parts[0], parts[1]
            out.append(self._parse_task_yaml(task_yaml, category, slug))
        return out

    def _parse_task_yaml(self, path: Path, category: str, slug: str) -> PredefinedTask:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        task_id = raw.get("task_id")
        name = raw.get("name")
        input_type = raw.get("input_type")
        if not task_id or not isinstance(task_id, str):
            raise ValueError(f"Missing task_id in {path}")
        if not name or not isinstance(name, str):
            raise ValueError(f"Missing name in {path}")
        if input_type not in VALID_INPUT_TYPES:
            raise ValueError(
                f"Invalid input_type {input_type!r} in {path}; "
                f"expected one of {sorted(VALID_INPUT_TYPES)}"
            )
        tags = raw.get("tags") or []
        if not isinstance(tags, list):
            tags = []
        tags = [str(x) for x in tags]
        backends = raw.get("backends")
        if backends is not None and not isinstance(backends, list):
            backends = None
        if backends is not None:
            backends = [str(b) for b in backends]
        difficulty = raw.get("difficulty")
        if difficulty is not None:
            difficulty = str(difficulty)
        verification_method = raw.get("verification_method")
        if (
            verification_method is not None
            and verification_method not in VALID_VERIFICATION_METHODS
        ):
            raise ValueError(
                f"Invalid verification_method {verification_method!r} in {path}; "
                f"expected 'hax' or 'aeneas'"
            )

        if verification_method is not None:
            verification_method = str(verification_method)
        else:
            verification_method = "aeneas"

        return PredefinedTask(
            task_id=task_id.strip(),
            name=name.strip(),
            input_type=input_type,
            task_dir=path.parent.resolve(),
            category=category,
            slug=slug,
            rust_input_file=str(raw.get("rust_input_file") or "input.rs"),
            nl_input_file=str(raw.get("nl_input_file") or "input.txt"),
            crate_dir=str(raw.get("crate_dir") or "crate"),
            tags=tags,
            difficulty=difficulty,
            backends=backends,
            verification_method=verification_method,
        )

    @staticmethod
    def materialize(
        workspace: Path,
        task: PredefinedTask,
        verification_method: str | None = None,
    ) -> None:
        """Populate *workspace* from *task* (workspace must already exist via ``BenchmarkWorkspace.create``)."""
        cfg = BenchmarkWorkspace.load_config(workspace)
        try:
            rel_source = task.task_dir.relative_to(_REPO_ROOT)
        except ValueError:
            rel_source = task.task_dir
        cfg.task_id = task.task_id
        cfg.task_source_path = str(rel_source).replace("\\", "/")
        cfg.input_type = task.input_type

        effective_method = verification_method or task.verification_method
        if effective_method:
            cfg.verification_method = effective_method

        if task.backends:
            cfg.backends = list(task.backends)

        if task.input_type == "rust_code":
            src_file = task.task_dir / task.rust_input_file
            if not src_file.is_file():
                raise FileNotFoundError(f"Rust input missing: {src_file}")
            body = src_file.read_text(encoding="utf-8")
            (workspace / "src" / "lib.rs").write_text(body, encoding="utf-8")
            (workspace / "input.rs").write_text(body, encoding="utf-8")
            cfg.input_file = "input.rs"

        elif task.input_type == "natural_language":
            src_file = task.task_dir / task.nl_input_file
            if not src_file.is_file():
                raise FileNotFoundError(f"Natural-language input missing: {src_file}")
            body = src_file.read_text(encoding="utf-8")
            (workspace / "input.rs").write_text(body, encoding="utf-8")
            cfg.input_file = "input.rs"

        elif task.input_type == "cargo_crate":
            crate_path = task.task_dir / task.crate_dir
            _merge_copy_tree(crate_path, workspace)
            ensure_benchmark_dev_dependencies(workspace / "Cargo.toml")
            cfg.input_file = "input.rs"

        BenchmarkWorkspace.write_config(workspace, cfg)
