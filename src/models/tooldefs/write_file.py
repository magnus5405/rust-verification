from __future__ import annotations


from pydantic import BaseModel, Field


from src.models.tooldefs.helpers import bump_lean_lsp_invalidation, safe_resolve
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class WriteFileParams(BaseModel):
    """Parameters for writing a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")
    content: str = Field(description="Full file content to write")


def line_is_hax_annotation(line: str) -> bool:
    # Check if an added line of code is a Hax annotation
    line = line.strip()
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


async def write_file(runtime: ToolRuntime, params: WriteFileParams) -> dict:
    target = safe_resolve(runtime.ws, params.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized_path = str(target.relative_to(runtime.ws)).replace("\\", "/")

    if relative_path_is_src_lib_rs(normalized_path):
        # If the file being written is src/lib.rs, check if any added lines are Hax annotations
        existing_file = runtime.ws / "src" / "lib.rs"
        existing_content = (
            existing_file.read_text(encoding="utf-8") if existing_file.exists() else ""
        )
        existing_lines = existing_content.splitlines()
        new_lines = params.content.splitlines()
        no_added_code: bool = True
        index: int = 0
        while index < len(existing_lines):
            if existing_lines[index] == new_lines[index]:
                index += 1
                continue
            if not line_is_hax_annotation(new_lines[index]):
                no_added_code = False
                break
            new_lines.pop(index)

        if not no_added_code:
            runtime.record(
                tool_name="write_file",
                exit_code=1,
                stdout=normalized_path,
                stderr="Attempt to write lib.rs with additional lines that are not Hax annotations.\n"
                "        Hax-annotation should only be done by inserting new lines containing the annotations.",
            )
            return {"status": "error", "path": normalized_path}

    target.write_text(params.content, encoding="utf-8")
    bump_lean_lsp_invalidation(runtime.ws, target)

    if normalized_path.startswith("src/") and hasattr(runtime.pipeline, "on_src_written"):
        runtime.pipeline.on_src_written()
    elif normalized_path.startswith("tests/") and hasattr(runtime.pipeline, "on_tests_written"):
        runtime.pipeline.on_tests_written()

    runtime.record(
        tool_name="write_file",
        exit_code=0,
        stdout=normalized_path,
        stderr="",
    )
    return {"status": "ok", "path": normalized_path}


def write_file_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: WriteFileParams) -> dict:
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
