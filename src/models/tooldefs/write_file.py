from __future__ import annotations

from typing import Any
import time
from pydantic import BaseModel, Field


from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    bump_lean_lsp_invalidation,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class WriteFileParams(BaseModel):
    """Parameters for writing a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")
    content: str = Field(description="Full file content to write")


def line_is_hax_annotation(line: str) -> bool:
    # Check if an added line of code is a Hax annotation
    line = line.strip()
    if line.startswith("hax_lib::") and line.endswith(";"):
        line = line[:-1]
    if line.startswith("#[hax_lib::requires(") and line.endswith(")]"):
        return True
    if line.startswith("#[hax_lib::") and line.endswith(")]"):
        return True
    if line.startswith("#[hax_lib::ensures(") and line.endswith(")]"):
        return True
    if line.startswith("hax_lib::") and line.endswith(")"):
        return True
    return False


def relative_path_is_src_lib_rs(path: str) -> bool:
    return path.replace("\\", "/") == "src/lib.rs"


def current_pipeline_stage_name(runtime: ToolRuntime) -> str:
    pipeline = getattr(runtime, "pipeline", None)
    if pipeline is None or not hasattr(pipeline, "current_stage_name"):
        return ""
    stage_name = pipeline.current_stage_name()
    return stage_name if isinstance(stage_name, str) else ""


def only_adds_hax_annotations(existing_lines: list[str], new_lines: list[str]) -> bool:
    if not existing_lines:
        return False

    existing_index = 0
    new_index = 0
    while new_index < len(new_lines):
        if (
            existing_index < len(existing_lines)
            and existing_lines[existing_index].strip() == new_lines[new_index].strip()
        ):
            existing_index += 1
            new_index += 1
            continue
        if line_is_hax_annotation(new_lines[new_index].strip()):
            new_index += 1
            continue
        return False

    return existing_index == len(existing_lines)


async def write_file(runtime: ToolRuntime, params: WriteFileParams) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    target = safe_resolve(runtime.ws, params.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized_path = str(target.relative_to(runtime.ws)).replace("\\", "/")

    if relative_path_is_src_lib_rs(normalized_path):
        # If the file being written is input/lib.rs, check if any added lines are Hax annotations
        existing_file = runtime.ws / "src" / "src.rs"
        existing_content = (
            existing_file.read_text(encoding="utf-8") if existing_file.exists() else ""
        )

        input_file = runtime.ws / "input.rs"
        input_content = (
            input_file.read_text(encoding="utf-8")
        )
        input_lines = input_content.splitlines()

        existing_lines = existing_content.splitlines()
        new_lines = params.content.splitlines()
        generating_initial_code = (
            current_pipeline_stage_name(runtime) == "generate_code" and not existing_lines
        )

        if not generating_initial_code and not only_adds_hax_annotations(
            input_lines,
            new_lines,
        ):
            outcome = runtime.record(
                tool_name="write_file",
                exit_code=1,
                stdout=normalized_path,
                stderr="Attempt to write lib.rs with additional lines that are not Hax annotations.\n"
                "        Hax-annotation should only be done by inserting new lines containing the annotations.",
                duration_seconds=time.monotonic() - start_time_seconds,
            )
            return add_pipeline_notification(
                {"status": "error", "path": normalized_path},
                outcome,
            )

    target.write_text(params.content, encoding="utf-8")
    bump_lean_lsp_invalidation(runtime.ws, target)

    outcome = runtime.record(
        tool_name="write_file",
        exit_code=0,
        stdout=normalized_path,
        stderr="",
        duration_seconds=time.monotonic() - start_time_seconds,
    )
    return add_pipeline_notification({"status": "ok", "path": normalized_path}, outcome)


def write_file_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: WriteFileParams) -> dict[str, Any]:
        return await write_file(runtime, params)

    return ToolDef(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_unit.rs', 'tests/test_prop.rs', etc. "
            "Writing to src/ resets the build - you must re-run cargo_build. "
            "Writing to tests/ resets test status - you must re-run cargo_test."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=WriteFileParams,
    )
