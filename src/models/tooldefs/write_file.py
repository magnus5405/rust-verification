
from __future__ import annotations


from pydantic import BaseModel, Field


from src.models.tooldefs.helpers import is_generated_lean_path, safe_resolve, source_has_hax_annotations, workspace_has_tests
from src.models.tooldefs.types import ToolDef
from src.models.tools import ToolRuntime

class WriteFileParams(BaseModel):
    """Parameters for writing a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")
    content: str = Field(description="Full file content to write")


async def write_file(runtime: ToolRuntime, params: WriteFileParams) -> dict:
    if is_generated_lean_path(params.path):
        return {
            "status": "blocked",
            "exit_code": -1,
            "error": (
                "BLOCKED: Editing generated Lean files (proofs/lean/, extraction/*.lean) is not allowed. "
                "Go back to stage 4: fix hax annotations in src/lib.rs, then rerun "
                "cargo_build and cargo_hax_into_lean."
            ),
        }
    # Reject smoke/trivial tests when writing to test_unit.rs
    if params.path.replace("\\", "/").endswith("tests/test_unit.rs"):
        if "assert!(true)" in params.content and "assert_eq!" not in params.content:
            return {
                "status": "blocked",
                "exit_code": -1,
                "error": (
                    "BLOCKED: Do not write smoke tests (e.g. assert!(true) only). "
                    "Write tests with assert_eq! that check actual function results. "
                    "Use subagent_write_rust_tests for baseline tests."
                ),
            }
    target = safe_resolve(runtime.ws, params.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = target.read_text(encoding="utf-8") if target.exists() else None
    target.write_text(params.content, encoding="utf-8")
    changed = existing != params.content
    if params.path.replace("\\", "/").startswith("src/"):
        if changed:
            if workspace_has_tests(runtime.ws):
                # state.note_tests_present()
                pass
            if source_has_hax_annotations(params.content):
                # state.note_hax_annotations_present()
                pass
            # state.on_src_written()
    elif params.path.replace("\\", "/").startswith("tests/"):
        if changed:
            if "#[test]" in params.content:
                # state.note_tests_present()
                pass
            # state.on_tests_written()
    return {"status": "ok", "path": str(target.relative_to(runtime.ws))}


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