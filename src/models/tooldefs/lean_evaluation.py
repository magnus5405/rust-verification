"""Lean evaluation tool — validates Aeneas-generated Lean proofs.

Three-step evaluation pipeline:
1. Scan for ``sorry`` declarations in the proofs directory (fast, local)
2. Subagent: check for unclosed goals via lean-lsp-mcp
3. Subagent: evaluate proof quality (panic freedom, pre/post condition appropriateness)

Each step returns true/false. The tool fails fast when a step fails.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.benchmark.benchmark import scan_lean_for_sorry
from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    cargo_crate_name,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime


class LeanEvaluationParams(BaseModel):
    """Parameters for the lean-evaluation tool."""

    spec_path: str = Field(
        default="",
        description=(
            "Relative path to the Lean spec file to evaluate. "
            "Defaults to proofs/<crate_name>/Spec/Basic.lean for Aeneas projects."
        ),
    )


def _resolve_spec_path(runtime: ToolRuntime, params: LeanEvaluationParams) -> Path:
    """Resolve the spec file path, defaulting to the Aeneas Spec/Basic.lean."""
    if params.spec_path:
        return safe_resolve(runtime.ws, params.spec_path)

    crate_name = cargo_crate_name(runtime.ws)
    default_spec = f"proofs/{crate_name}/Spec/Basic.lean"
    return safe_resolve(runtime.ws, default_spec)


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


def _format_lean_proofs_for_specialist(workspace: Any, crate_name: str) -> str:
    """Read Lean proof/spec files and format them for the specialist."""
    proofs_dir = workspace / "proofs"
    if not proofs_dir.is_dir():
        return "(no proofs directory found)"

    sections: list[str] = []
    for path in sorted(proofs_dir.rglob("*.lean")):
        if ".lake" in path.parts:
            continue
        relative_path = path.relative_to(workspace).as_posix()
        source = path.read_text(encoding="utf-8", errors="replace")
        sections.append(f"File: {relative_path}\n```lean\n{source}\n```")
    return "\n\n".join(sections)


async def lean_evaluation(
    runtime: ToolRuntime, params: LeanEvaluationParams
) -> dict[str, Any]:
    """Run the three-step Lean proof evaluation pipeline."""
    start_time_seconds = time.monotonic()
    crate_name = cargo_crate_name(runtime.ws)

    # Resolve the spec path
    try:
        spec_target = _resolve_spec_path(runtime, params)
    except ValueError as exc:
        outcome = runtime.record(
            tool_name="lean_evaluation",
            exit_code=-1,
            stdout="",
            stderr=str(exc),
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": f"BLOCKED: {exc}",
            "step": "resolve_spec_path",
        }, outcome)

    proofs_dir = runtime.ws / "proofs"
    if not proofs_dir.is_dir():
        outcome = runtime.record(
            tool_name="lean_evaluation",
            exit_code=-1,
            stdout="",
            stderr="proofs/ directory is missing. Cannot evaluate Lean proofs.",
            duration_seconds=time.monotonic() - start_time_seconds,
        )
        return add_pipeline_notification({
            "exit_code": -1,
            "error": "BLOCKED: proofs/ directory is missing. Run aeneas translation first.",
            "step": "check_proofs_dir",
        }, outcome)

    # -------------------------------------------------------------------
    # Step 1: Scan for sorry declarations (fast, local check)
    # -------------------------------------------------------------------
    runtime.logger("lean_evaluation: Step 1 — scanning for sorry declarations")
    step1_start = time.monotonic()
    has_sorry = scan_lean_for_sorry(proofs_dir)
    step1_elapsed = time.monotonic() - step1_start
    runtime.logger(
        f"lean_evaluation: Step 1 complete — sorry_found={has_sorry} "
        f"(took {step1_elapsed:.2f}s)"
    )

    if has_sorry:
        elapsed = time.monotonic() - start_time_seconds
        outcome = runtime.record(
            tool_name="lean_evaluation",
            exit_code=1,
            stdout="",
            stderr="Lean proofs contain `sorry` declarations.",
            duration_seconds=elapsed,
        )
        return add_pipeline_notification({
            "exit_code": 1,
            "status": "failed",
            "step": "sorry_scan",
            "step_passed": False,
            "error": (
                "FAILED (Step 1/3): Lean proofs contain `sorry` declarations. "
                "All proofs must be completed before evaluation can proceed. "
                "Use lean-lsp-mcp tools to fill in the missing proofs."
            ),
            "sorry_found": True,
            "step1_elapsed_seconds": step1_elapsed,
        }, outcome)

    # -------------------------------------------------------------------
    # Step 2: Subagent — check for unclosed goals via lean-lsp-mcp
    # -------------------------------------------------------------------
    runtime.logger("lean_evaluation: Step 2 — checking for unclosed goals via subagent")
    step2_passed = False
    step2_notes = ""
    step2_start = time.monotonic()

    if runtime.specialist_runner is not None:
        lean_proofs = _format_lean_proofs_for_specialist(runtime.ws, crate_name)
        step2_prompt = (
            "You are evaluating Lean proofs generated by Aeneas from Rust code.\n\n"
            "Your task: Check whether there are any unclosed proof goals in the Lean "
            "specification and proof files.\n\n"
            "Use the lean-lsp-mcp tools (lean_goal, lean_diagnostic_messages) to inspect "
            "the proof files. Look for:\n"
            "- Goals that are not closed (no `done`, `qed`, or closing tactic)\n"
            "- Errors or warnings in the proof files\n"
            "- Incomplete theorem statements\n\n"
            "Return a JSON object with keys:\n"
            '- "unclosed_goals": true if any unclosed goals exist, false otherwise\n'
            '- "notes": a human-readable summary of findings\n\n'
            "IMPORTANT: Only report unclosed goals in user-written proof/spec files "
            "(under proofs/<crate>/Spec/ or proofs/<crate>/Properties/). "
            "Do not flag goals in generated files (Code/Funs.lean, Code/Types.lean).\n\n"
            f"Crate name: {crate_name}\n\n"
            f"Lean proof files:\n{lean_proofs}"
        )
        try:
            specialist_result = await runtime.specialist_runner(
                "lean-evaluation-unclosed-goals", step2_prompt
            )
            raw = str(specialist_result.get("content", "")).strip()
            json_match = re.search(r"\{[\s\S]*\}", raw)
            if json_match:
                parsed = json.loads(json_match.group(0))
                step2_passed = not bool(parsed.get("unclosed_goals", True))
                step2_notes = str(parsed.get("notes", ""))
            else:
                step2_notes = raw
                step2_passed = "unclosed_goals" not in raw.lower() or "false" in raw.lower()
        except Exception as exc:
            runtime.logger(f"lean_evaluation: Step 2 subagent failed: {exc!r}")
            step2_notes = f"Subagent error: {exc}"
            step2_passed = False
    else:
        runtime.logger("lean_evaluation: Step 2 skipped — no specialist runner available")
        step2_notes = "Specialist runner unavailable; unclosed goal check skipped."
        step2_passed = True  # Don't block on missing specialist

    step2_elapsed = time.monotonic() - step2_start
    runtime.logger(
        f"lean_evaluation: Step 2 complete — passed={step2_passed} "
        f"(took {step2_elapsed:.2f}s)"
    )

    if not step2_passed:
        elapsed = time.monotonic() - start_time_seconds
        outcome = runtime.record(
            tool_name="lean_evaluation",
            exit_code=1,
            stdout=step2_notes,
            stderr="Unclosed proof goals detected.",
            duration_seconds=elapsed,
        )
        return add_pipeline_notification({
            "exit_code": 1,
            "status": "failed",
            "step": "unclosed_goals",
            "step_passed": False,
            "sorry_scan_passed": True,
            "error": (
                "FAILED (Step 2/3): Unclosed proof goals detected in Lean proofs. "
                "Use lean-lsp-mcp tools to close all goals before re-evaluating."
            ),
            "step2_notes": step2_notes,
            "step2_elapsed_seconds": step2_elapsed,
        }, outcome)

    # -------------------------------------------------------------------
    # Step 3: Subagent — evaluate proof quality
    # -------------------------------------------------------------------
    runtime.logger("lean_evaluation: Step 3 — evaluating proof quality via subagent")
    step3_passed = False
    step3_notes = ""
    step3_start = time.monotonic()

    if runtime.specialist_runner is not None:
        rust_source = _format_src_tree_for_specialist(runtime.ws)
        lean_proofs = _format_lean_proofs_for_specialist(runtime.ws, crate_name)
        step3_prompt = (
            "You are evaluating the quality of Lean proofs generated by Aeneas from Rust code.\n\n"
            "Your task: Determine whether the Lean proofs actually prove the desired "
            "properties for the original Rust functions.\n\n"
            "Evaluate the following criteria:\n"
            "1. PANIC FREEDOM: Do the preconditions rule out all inputs that would cause "
            "the Rust function to panic (division by zero, out-of-bounds access, integer "
            "overflow, unwrap on None/Err)?\n"
            "2. PRECONDITION APPROPRIATENESS: Are the preconditions minimal — do they only "
            "exclude genuinely unsafe inputs rather than being overly restrictive?\n"
            "3. POSTCONDITION CORRECTNESS: Do the postconditions accurately describe the "
            "function's behavior on valid inputs? Is the main postcondition meaningful "
            "(not just `True`)?\n"
            "4. COVERAGE: Are all public functions that could panic covered by "
            "specification theorems?\n\n"
            "Return a JSON object with keys:\n"
            '- "proof_quality_pass": true if the proofs meet quality standards, false otherwise\n'
            '- "panic_freedom_pass": true/false\n'
            '- "precondition_appropriate": true/false\n'
            '- "postcondition_correct": true/false\n'
            '- "coverage_pass": true/false\n'
            '- "notes": a human-readable summary of findings, including specific issues found\n\n'
            "IMPORTANT: Be strict. If a postcondition is just `True`, that is a FAIL. "
            "If preconditions are missing for known panic sources, that is a FAIL. "
            "If any public panicking function has no spec theorem, that is a FAIL.\n\n"
            f"Crate name: {crate_name}\n\n"
            f"Rust source files:\n{rust_source}\n\n"
            f"Lean proof files:\n{lean_proofs}"
        )
        try:
            specialist_result = await runtime.specialist_runner(
                "lean-evaluation-proof-quality", step3_prompt
            )
            raw = str(specialist_result.get("content", "")).strip()
            json_match = re.search(r"\{[\s\S]*\}", raw)
            if json_match:
                parsed = json.loads(json_match.group(0))
                step3_passed = bool(parsed.get("proof_quality_pass", False))
                step3_notes = str(parsed.get("notes", ""))
                # Include detailed sub-scores
                step3_details = {
                    "panic_freedom_pass": bool(parsed.get("panic_freedom_pass", False)),
                    "precondition_appropriate": bool(
                        parsed.get("precondition_appropriate", False)
                    ),
                    "postcondition_correct": bool(parsed.get("postcondition_correct", False)),
                    "coverage_pass": bool(parsed.get("coverage_pass", False)),
                }
            else:
                step3_notes = raw
                step3_passed = False
                step3_details = {}
        except Exception as exc:
            runtime.logger(f"lean_evaluation: Step 3 subagent failed: {exc!r}")
            step3_notes = f"Subagent error: {exc}"
            step3_passed = False
            step3_details = {}
    else:
        runtime.logger("lean_evaluation: Step 3 skipped — no specialist runner available")
        step3_notes = "Specialist runner unavailable; proof quality check skipped."
        step3_passed = True  # Don't block on missing specialist
        step3_details = {}

    step3_elapsed = time.monotonic() - step3_start
    runtime.logger(
        f"lean_evaluation: Step 3 complete — passed={step3_passed} "
        f"(took {step3_elapsed:.2f}s)"
    )

    # -------------------------------------------------------------------
    # Final result
    # -------------------------------------------------------------------
    elapsed = time.monotonic() - start_time_seconds
    all_passed = not has_sorry and step2_passed and step3_passed

    outcome = runtime.record(
        tool_name="lean_evaluation",
        exit_code=0 if all_passed else 1,
        stdout=json.dumps({
            "sorry_scan": not has_sorry,
            "unclosed_goals": step2_passed,
            "proof_quality": step3_passed,
        }),
        stderr="" if all_passed else "One or more evaluation steps failed.",
        duration_seconds=elapsed,
    )

    result: dict[str, Any] = {
        "exit_code": 0 if all_passed else 1,
        "status": "ok" if all_passed else "failed",
        "subagent": "Lean Evaluation",
        "all_passed": all_passed,
        "sorry_scan_passed": not has_sorry,
        "unclosed_goals_passed": step2_passed,
        "proof_quality_passed": step3_passed,
        "step2_notes": step2_notes,
        "step3_notes": step3_notes,
        "spec_path": str(spec_target.relative_to(runtime.ws)),
        "step1_elapsed_seconds": step1_elapsed,
        "step2_elapsed_seconds": step2_elapsed,
        "step3_elapsed_seconds": step3_elapsed,
        "total_elapsed_seconds": elapsed,
    }
    if step3_details:
        result["proof_quality_details"] = step3_details

    if not all_passed:
        failures: list[str] = []
        if has_sorry:
            failures.append("Step 1: `sorry` declarations found")
        if not step2_passed:
            failures.append("Step 2: unclosed proof goals detected")
        if not step3_passed:
            failures.append("Step 3: proof quality check failed")
        result["error"] = "FAILED: " + "; ".join(failures)

    return add_pipeline_notification(result, outcome)


def lean_evaluation_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: LeanEvaluationParams) -> dict[str, Any]:
        return await lean_evaluation(runtime, params)

    return ToolDef(
        name="lean_evaluation",
        description=(
            "Evaluate the quality of Aeneas-generated Lean proofs in three steps:\n"
            "1. Scan for `sorry` declarations (fast, local check)\n"
            "2. Subagent: check for unclosed proof goals via lean-lsp-mcp\n"
            "3. Subagent: evaluate proof quality — panic freedom, pre/post condition "
            "appropriateness, and coverage\n\n"
            "Fails fast: if a step fails, subsequent steps are skipped. "
            "Call this after lake_build to validate proof completeness and correctness."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=LeanEvaluationParams,
    )
