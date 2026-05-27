from __future__ import annotations

import json
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from src.benchmark.aeneas_util import (
    _copy_cached_aeneas_packages,
    _tool_binary,
    create_file_structure_aeneas,
)
from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    cargo_crate_name,
    run_cmd,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class AeneasInitSubagentParams(BaseModel):
    """Parameters for the aeneas-init specialist subagent."""

    exclusions_path: str = Field(
        default="specs/aeneas_exclusions.txt",
        description="Relative path where the list of safe (non-panicking) functions to exclude will be written",
    )


def _format_src_tree_for_specialist(workspace: Any) -> str:
    """Read all Rust source files under src/ and format them for the specialist."""
    src_root = workspace / "src"
    source_sections: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file() or path.suffix != ".rs":
            continue
        relative_path = path.relative_to(workspace).as_posix()
        source = path.read_text(encoding="utf-8", errors="replace")
        source_sections.append(f"File: {relative_path}\n```rust\n{source}\n```")
    return "\n\n".join(source_sections)


def _parse_exclusion_list(raw: str) -> list[str]:
    """Extract function exclusion entries from specialist output.

    Accepts JSON arrays, newline-separated lists, or markdown code blocks
    containing either format.
    """
    text = raw.strip()
    if not text:
        return []

    # Try JSON array first
    json_match = re.search(r"\[[\s\S]*?\]", text)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except json.JSONDecodeError:
            pass

    # Try code-fenced content
    code_match = re.search(r"```[\s\S]*?\n([\s\S]*?)```", text)
    if code_match:
        inner = code_match.group(1).strip()
        # Try JSON inside code fence
        json_inner = re.search(r"\[[\s\S]*?\]", inner)
        if json_inner:
            try:
                parsed = json.loads(json_inner.group(0))
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
        # Fall back to line-by-line
        return [line.strip() for line in inner.splitlines() if line.strip()]

    # Fall back to line-by-line
    return [line.strip() for line in text.splitlines() if line.strip()]


async def aeneas_init_subagent(
    runtime: ToolRuntime, params: AeneasInitSubagentParams
) -> dict[str, Any]:
    start_time_seconds = time.monotonic()

    # Guard: src/ must exist with at least one .rs file
    src_dir = runtime.ws / "src"
    if not src_dir.is_dir():
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(time.monotonic() - start_time_seconds)
        outcome = runtime.record(
            tool_name="aeneas_init_subagent",
            exit_code=-1,
            stdout="",
            stderr="src/ directory is missing. Cannot scan for panic-free functions.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": (
                "BLOCKED: src/ directory is missing. "
                "Write source code to src/ before invoking the aeneas-init subagent."
            ),
        }, outcome)

    rs_files = list(src_dir.rglob("*.rs"))
    if not rs_files:
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(time.monotonic() - start_time_seconds)
        outcome = runtime.record(
            tool_name="aeneas_init_subagent",
            exit_code=-1,
            stdout="",
            stderr="No .rs files found under src/. Cannot scan for panic-free functions.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": (
                "BLOCKED: No .rs files found under src/. "
                "Write source code to src/ before invoking the aeneas-init subagent."
            ),
        }, outcome)

    crate_source = _format_src_tree_for_specialist(runtime.ws)
    exclusions: list[str] = []
    notes = ""

    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Analyze the following Rust crate source and identify every function that "
            "is provably panic-free (cannot panic under any input).\n\n"
            "A function is panic-free if it contains NONE of these patterns:\n"
            "- Array/slice indexing without bounds checks (arr[i] where i may be out of bounds)\n"
            "- Integer division or remainder that could divide by zero\n"
            "- Integer arithmetic that could overflow in debug mode (+, -, *, <<, >>)\n"
            "- Explicit panic!(), unreachable!(), todo!(), unimplemented!() calls\n"
            "- unwrap() or expect() on Option/Result\n"
            "- assert!() or assert_eq!() that could fail\n"
            "- Indexing into Vec or other collections without bounds checks\n\n"
            "For each function that is provably panic-free, determine the fully qualified Rust path "
            "suitable for charon's --exclude option. The format should be one of:\n"
            '- "crate_name::module::function_name" for free functions\n'
            '- "crate_name::module::StructName::method_name" for inherent methods\n'
            '- "{impl crate_name::module::TraitName for crate_name::module::TypeName}" for trait impls\n\n'
            "Return a JSON object with keys:\n"
            '- "exclusions": a JSON array of strings, each a charon-compatible exclusion path '
            "for a function that is provably panic-free and should be excluded from translation\n"
            '- "notes": a human-readable summary of which functions were excluded (safe) and '
            "which were kept (may panic)\n\n"
            "IMPORTANT: The goal is to exclude safe functions so that charon/aeneas only "
            "translates the functions that CAN panic. Only exclude functions you are certain "
            "cannot panic. If there is any doubt, keep the function (do not exclude it).\n\n"
            f"Crate source files:\n{crate_source}"
        )
        try:
            runtime.logger("Invoking specialist runner: aeneas-init")
            specialist_result = await runtime.specialist_runner(
                "aeneas-init", specialist_prompt
            )
            raw = str(specialist_result.get("content", "")).strip()
            json_match = re.search(r"\{[\s\S]*\}", raw)
            if json_match:
                parsed = json.loads(json_match.group(0))
                exclusions = [
                    str(item).strip()
                    for item in parsed.get("exclusions", [])
                    if str(item).strip()
                ]
                notes = str(parsed.get("notes", ""))
            else:
                # Fall back to line-by-line parsing
                exclusions = _parse_exclusion_list(raw)
                notes = raw
        except Exception as exc:
            runtime.logger(f"Specialist runner aeneas-init failed: {exc!r}")
            exclusions = []
            notes = ""

    if not exclusions:
        message = (
            "No provably panic-free functions identified. All functions may panic, "
            "so none will be excluded from Aeneas translation."
        )
        runtime.logger(message)
        notes = notes or message

    # Write exclusions file (always write, even when empty)
    exclusions_target = safe_resolve(runtime.ws, params.exclusions_path)
    exclusions_target.parent.mkdir(parents=True, exist_ok=True)
    existing_exclusions = (
        exclusions_target.read_text(encoding="utf-8") if exclusions_target.exists() else ""
    )
    exclusions_text = "\n".join(exclusions) + ("\n" if exclusions else "")
    exclusions_changed = existing_exclusions != exclusions_text
    if exclusions_changed or not exclusions_target.exists():
        exclusions_target.write_text(exclusions_text, encoding="utf-8")

    # Write companion notes file (always write, even when empty)
    notes_target = safe_resolve(runtime.ws, "specs/aeneas_exclusion_notes.txt")
    notes_target.parent.mkdir(parents=True, exist_ok=True)
    existing_notes = notes_target.read_text(encoding="utf-8") if notes_target.exists() else ""
    notes_changed = existing_notes != notes
    if notes_changed or not notes_target.exists():
        notes_target.write_text(notes, encoding="utf-8")

    # -----------------------------------------------------------------------
    # Run charon with --exclude to generate the LLBC file, then run aeneas
    # -----------------------------------------------------------------------
    crate_name = cargo_crate_name(runtime.ws)
    charon_result: dict[str, Any] = {"exit_code": -1, "stdout": "", "stderr": ""}
    aeneas_result: dict[str, Any] = {"exit_code": -1, "stdout": "", "stderr": ""}

    # Build charon command with --exclude for each safe function
    charon_args = [
        _tool_binary("charon"),
        "cargo",
        "--preset=aeneas",
        f"--dest-file={runtime.ws / f'{crate_name}.llbc'}",
    ]
    for exclusion in exclusions:
        charon_args.append(f"--exclude={exclusion}")

    runtime.logger(
        f"Running charon with {len(exclusions)} exclusions "
        f"(crate={crate_name}, dest={crate_name}.llbc)"
    )
    charon_result = await run_cmd(
        *charon_args,
        cwd=runtime.ws,
        timeout=300,
        on_output=runtime.on_output,
    )

    if charon_result["exit_code"] != 0:
        elapsed = time.monotonic() - start_time_seconds
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(elapsed)
        outcome = runtime.record(
            tool_name="aeneas_init_subagent",
            exit_code=charon_result["exit_code"],
            stdout=charon_result.get("stdout", ""),
            stderr=charon_result.get("stderr", ""),
            duration_seconds=elapsed,
        )
        return add_pipeline_notification({
            "exit_code": charon_result["exit_code"],
            "status": "charon_failed",
            "subagent": "Aeneas Init",
            "excluded_functions": len(exclusions),
            "error": f"charon failed: {charon_result.get('stderr', '')}",
            "exclusions_path": str(exclusions_target.relative_to(runtime.ws)),
            "notes_path": str(notes_target.relative_to(runtime.ws)),
        }, outcome)

    # Run aeneas to generate Lean code
    runtime.logger(
        f"Running aeneas -backend lean {crate_name}.llbc "
        f"-dest proofs -subdir /{crate_name}/Code -split-files -namespace {crate_name}"
    )
    aeneas_result = await run_cmd(
        _tool_binary("aeneas"),
        "-backend",
        "lean",
        f"{crate_name}.llbc",
        "-dest",
        "proofs",
        "-subdir",
        f"/{crate_name}/Code",
        "-split-files",
        "-namespace",
        crate_name,
        cwd=runtime.ws,
        timeout=300,
        on_output=runtime.on_output,
    )

    # Rename template files if generated
    types_template = runtime.ws / "proofs" / crate_name / "Code" / "TypesExternal_Template.lean"
    if types_template.exists():
        types_template.rename(
            runtime.ws / "proofs" / crate_name / "Code" / "TypesExternal.lean"
        )

    funs_template = runtime.ws / "proofs" / crate_name / "Code" / "FunsExternal_Template.lean"
    if funs_template.exists():
        funs_template.rename(
            runtime.ws / "proofs" / crate_name / "Code" / "FunsExternal.lean"
        )

    # Create the Aeneas Lean project scaffold
    create_file_structure_aeneas(crate_name=crate_name, workspace=runtime.ws)

    # Copy cached Aeneas Lake packages
    _copy_cached_aeneas_packages(runtime.ws, runtime.on_output)

    elapsed = time.monotonic() - start_time_seconds
    if runtime.metrics is not None:
        runtime.metrics.add_hax_annotation_time(elapsed)

    aeneas_exit_code = aeneas_result.get("exit_code", -1)
    outcome = runtime.record(
        tool_name="aeneas_init_subagent",
        exit_code=aeneas_exit_code,
        stdout=aeneas_result.get("stdout", ""),
        stderr=aeneas_result.get("stderr", ""),
        duration_seconds=elapsed,
    )
    return add_pipeline_notification({
        "exit_code": aeneas_exit_code,
        "status": "ok" if aeneas_exit_code == 0 else "aeneas_failed",
        "subagent": "Aeneas Init",
        "excluded_functions": len(exclusions),
        "exclusions_changed": exclusions_changed,
        "notes_changed": notes_changed,
        "exclusions_path": str(exclusions_target.relative_to(runtime.ws)),
        "notes_path": str(notes_target.relative_to(runtime.ws)),
        "llbc_file": f"{crate_name}.llbc",
        "charon_exit_code": charon_result.get("exit_code"),
        "aeneas_exit_code": aeneas_exit_code,
    }, outcome)


def aeneas_init_subagent_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: AeneasInitSubagentParams) -> dict[str, Any]:
        return await aeneas_init_subagent(runtime, params)

    return ToolDef(
        name="aeneas_init_subagent",
        description=(
            "Run the specialist aeneas-init subagent. "
            "It scans Rust source under src/ for functions that are provably panic-free, "
            "then writes a charon-compatible exclusion list to specs/aeneas_exclusions.txt "
            "and analysis notes to specs/aeneas_exclusion_notes.txt. "
            "Call this before running charon/aeneas translation so that only panicking "
            "functions are translated into Lean code (safe functions are excluded)."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=AeneasInitSubagentParams,
    )
