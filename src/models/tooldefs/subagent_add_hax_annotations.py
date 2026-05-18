from __future__ import annotations

import json
import time
import re
from typing import Any

from pydantic import BaseModel, Field

from src.benchmark.instructions.skills import get_subagent_skill_instruction
from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    annotate_hax_subagent_content,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class SubagentAddHaxAnnotationsParams(BaseModel):
    """Parameters for the specialist hax-annotation subagent."""

    spec_path: str = Field(
        default="specs/hax_annotations.txt",
        description="Relative path where hax annotation notes will be written",
    )


async def subagent_add_hax_annotations(
    runtime: ToolRuntime, params: SubagentAddHaxAnnotationsParams
) -> dict[str, Any]:
    start_time_seconds = time.monotonic()
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        if runtime.metrics is not None:
            runtime.metrics.add_hax_annotation_time(time.monotonic() - start_time_seconds)

        outcome = runtime.record(
            tool_name="subagent_add_hax_annotations",
            exit_code=-1,
            stdout="",
            stderr="src/lib.rs is missing or empty. Cannot add hax annotations.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the hax subagent."
            ),
        }, outcome)

    lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
    annotated_source = ""
    notes = ""
    inserted = 0

    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Annotate the following Rust with hax contracts for cargo hax into lean.\n"
            "Return JSON with keys 'annotated_source' and 'notes'.\n"
            "Rules:\n"
            "- Keep code compilable\n"
            "- Add requires/ensures where missing\n"
            "- Preserve stronger existing contracts\n\n"
            f"Source:\n```rust\n{lib_source}\n```"
        )
        try:
            specialist_result = await runtime.specialist_runner("hax-annotator", specialist_prompt)
            raw = str(specialist_result.get("content", "")).strip()
            json_match = re.search(r"\{[\s\S]*\}", raw)
            if json_match:
                parsed = json.loads(json_match.group(0))
                annotated_source = str(parsed.get("annotated_source", ""))
                notes = str(parsed.get("notes", ""))
        except Exception:
            annotated_source = ""
            notes = ""

    if not annotated_source.strip():
        annotated_source, notes, inserted = annotate_hax_subagent_content(lib_source)
    else:
        annotated_source.count("hax_lib::requires")
    src_changed = annotated_source != lib_source
    if src_changed:
        lib_rs.write_text(annotated_source, encoding="utf-8")

    spec_target = safe_resolve(runtime.ws, params.spec_path)
    spec_target.parent.mkdir(parents=True, exist_ok=True)
    existing_notes = spec_target.read_text(encoding="utf-8") if spec_target.exists() else ""
    notes_changed = existing_notes != notes
    if notes_changed:
        spec_target.write_text(notes, encoding="utf-8")

    hax_dt = time.monotonic() - start_time_seconds
    if runtime.metrics is not None:
        runtime.metrics.add_hax_annotation_time(hax_dt)
    outcome = runtime.record(
        tool_name="subagent_add_hax_annotations",
        exit_code=0,
        stdout=notes,
        stderr="",
        duration_seconds=hax_dt,
    )
    return add_pipeline_notification({
        "exit_code": 0,
        "status": "ok",
        "subagent": "Hax Annotator",
        "annotated_functions": inserted,
        "src_changed": src_changed,
        "spec_changed": notes_changed,
        "src_path": "src/lib.rs",
        "spec_path": str(spec_target.relative_to(runtime.ws)),
    }, outcome)


def subagent_add_hax_annotations_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentAddHaxAnnotationsParams) -> dict[str, Any]:
        return await subagent_add_hax_annotations(runtime, params)

    return ToolDef(
        name="subagent_add_hax_annotations",
        description=(
            "Run the specialist hax-annotation subagent. "
            "It annotates src/lib.rs with hax_lib contracts and writes notes to specs/hax_annotations.txt. "
            "Call this before cargo_hax_into_lean.\n\n"
            + get_subagent_skill_instruction("subagent_add_hax_annotations")
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentAddHaxAnnotationsParams,
    )
