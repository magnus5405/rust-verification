"""Prompt templates and prompt metadata for benchmark workflows."""

from pathlib import Path

from src.benchmark.instructions.examples import (
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX,
    RUST_CODE_EXAMPLE_ARRAY_HAX,
    RUST_CODE_EXAMPLE_COUNTDOWN_HAX,
    RUST_CODE_EXAMPLE_INVARIANT_HAX,
    RUST_CODE_EXAMPLE_SQUARE_HAX,
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS,
    RUST_CODE_EXAMPLE_ARRAY_AENEAS,
    RUST_CODE_EXAMPLE_INVARIANT_AENEAS,
    RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS,
    RUST_CODE_EXAMPLE_RECURSIVE_AENEAS,
    RUST_CODE_EXAMPLE_SQUARE_AENEAS,
)

from src.benchmark.instructions.task_descriptions.cargo_crate_aeneas import CARGO_CRATE_AENEAS_TASKS
from src.benchmark.instructions.task_descriptions.common import SEQUENTIAL_STAGE_INSTRUCTIONS
from src.benchmark.instructions.task_descriptions.natural_language_aeneas import NATURAL_LANGUAGE_AENEAS_TASKS
from src.benchmark.instructions.task_descriptions.natural_language_hax import NATURAL_LANGUAGE_HAX_TASKS
from src.benchmark.instructions.task_descriptions.rust_code_aeneas import RUST_CODE_AENEAS_TASKS
from src.benchmark.instructions.task_descriptions.rust_code_hax import RUST_CODE_HAX_TASKS
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType

def overview_from_task_list(tasks: list[ tuple[str, str]]) -> str:
	"""Generate a concise overview of the pipeline stages from the task list."""
	overview_lines = []
	for i, (task_summary, _) in enumerate(tasks, start=1):
		overview_lines.append(f"Stage {i}: {task_summary}")
	return "\n".join(overview_lines)

def full_task_list_without_summaries(tasks: list[ tuple[str, str]]) -> str:
	"""Generate a full list of tasks without summaries."""
	task_lines = []
	for i, (_, task_description) in enumerate(tasks, start=1):
		formatted = task_description.format(stage_number=i) if task_description else ""
		task_lines.append(f"- {formatted}")
	return "\n".join(task_lines)

# Metadata for benchmark pipelines and prompts

BENCHMARK_PROMPT_BRIEFS: dict[str, str] = {
    "rust_code_hax": "Validate the provided Rust code via build, tests, hax translation, and Lean proof checks.",
    "natural_language_hax": "Generate Rust from the description, then build, test, annotate, and verify Lean proofs.",
    "rust_code_aeneas": "Validate the provided Rust code via build, tests, Aeneas theorems writing, and Lean proof checks.",
    "cargo_crate_aeneas": "Validate the provided Rust crate via build, crate-level tests, Aeneas theorems writing, and Lean proof checks.",
    "natural_language_aeneas": "Generate Rust from the description, then build, test, write Aeneas theorems, and verify Lean proofs.",
}

# Prompt templates for each benchmark workflow

## Context / Roles
RUST_CODE_ROLE = """\
You are an expert Rust developer and formal-verification engineer.
The user has provided Rust source code in `src/lib.rs` inside the benchmark workspace.
"""
CARGO_CRATE_ROLE = """\
You are an expert Rust developer and formal-verification engineer.
The user has provided a complete Rust crate inside the benchmark workspace.
"""
NATURAL_LANGUAGE_ROLE = """\
You are an expert Rust developer and formal-verification engineer.
The user has provided a natural-language description of the desired program.
"""

## Task / Goal
RUST_CODE_TASK_HAX = """\
The file `src/lib.rs` contains Rust code. Your job is to ensure the code is correct and fully verified by completing the benchmark pipeline stages.
By writing unit and property-based tests, adding hax annotations, and fixing code as needed, you will ensure the Rust code compiles, passes tests, translates to Lean with hax, and verifies with lake build.
"""
NATURAL_LANGUAGE_TASK_HAX = """\
You have been given a natural-language description of a Rust program. Your job is to implement the program in Rust, then ensure it is correct and fully verified by completing the benchmark pipeline stages.
By generating Rust code, writing unit and property-based tests, adding hax annotations, and fixing code as needed, you will ensure the Rust code compiles, passes tests, translates to Lean with hax, and verifies with lake build.
"""
RUST_CODE_TASK_AENEAS = """\
The file `src/lib.rs` contains Rust code. Your job is to ensure the code is correct and fully verified by completing the benchmark pipeline stages.
By writing unit and property-based tests, adding Aeneas theorems, you will ensure the Rust passes tests and verifies with lake build.
"""
CARGO_CRATE_TASK_AENEAS = """\
The workspace contains a complete Rust crate with `Cargo.toml`, `src/lib.rs`, and possibly additional modules. Your job is to benchmark the crate by testing its public API and proving panic freedom for the public functions that can actually panic.
Do not write Aeneas theorems for every function by default.
First inspect the entire crate, including public modules and callees reached from public functions, and identify only the functions that can panic.
Panic paths include indexing, unwrap/expect, arithmetic overflow, explicit panic/assert, remove on an invalid index, division by zero, and other partial operations.
For those panic-capable functions, write Aeneas theorems with the preconditions needed to make execution safe and postconditions that capture the relevant state.
Functions that cannot panic should be covered by crate-level unit/property tests and do not need dedicated Aeneas panic-freedom theorems, even if their generated Lean code uses a monad-like result type.
Do not add Aeneas proof obligations for crate functions that are absent from that file unless you discover a real panic path the heuristic missed.
You can consider the proof sound when no goals are left to solve for each theorem, and the Lean files build with lake build.
"""

NATURAL_LANGUAGE_TASK_AENEAS = """\
You have been given a natural-language description of a Rust program. Your job is to implement the program in Rust, then ensure it is correct and fully verified by completing the benchmark pipeline stages.
By generating Rust code, writing unit and property-based tests, adding Aeneas theorems, and fixing code as needed, you will ensure the Rust code compiles, passes tests, and verifies with lake build.
The goal of this benchmark is to verify formal correctness and panic freedom
using pre- and postconditions as proof obligations.

You must write the straightforward, direct implementation of the requested behavior.
Working around potential panics by using wrapping_*, saturating_*, checked_*,
overflowing_*, clamping, modulo reductions, or any other operation that silently
alters the mathematical semantics is strictly forbidden under any circumstances.

Doing so defeats the entire purpose of this benchmark: formal verification is meant
to prove that the direct implementation is panic-free — not to hide panics behind
behavior-changing alternatives.

If an operation is only valid on part of the input domain, that is fine.
Keep the direct operation as-is. The required preconditions for panic freedom
belong in the specification and proof stages, not in the implementation.


Example of a FORBIDDEN implementation:
    fn add(a: u32, b: u32) -> u32 
        a.wrapping_add(b) // WRONG: hides overflow, destroys proof obligation
    

Example of the REQUIRED implementation:
    fn add(a: u32, b: u32) -> u32 
        a + b // correct: direct operation, panic freedom proved via precondition
    

Before writing any code, remind yourself: if it compiles without panicking
because of a fallback operation, it is wrong. Use the direct operation. Always.
"""

TASK_NAVIGATION = """\
TASK NAVIGATION:
- Use `list_tasks` to inspect the available stages when needed.
- Use `get_current_task_description` to confirm the current stage before acting.
- Successful stage-goal tools automatically advance the pipeline. When a tool result
  includes `pipeline.advanced: true`, continue with the new current task and do not
  call `advance_to_next_task` for the completed stage.
- For stages whose objective is not tied to a stage-goal tool, call
  `advance_to_next_task` after you have completed the stage work.
- If a stage fails or you need to return to the prerequisite stage, call `return_to_previous_task`.
"""

SEQUENTIAL_TASK_NAVIGATION = """\
TASK NAVIGATION:
- Start with the current stage objective from the TASK section. Use the stage-goal tool directly when the task names one.
- Use `get_current_task_description`, `list_tasks`, or `list_previous_task_summaries` only if the stage instructions or handoff context are unclear.
- Successful stage-goal tools automatically advance the pipeline. When a tool result
  includes `pipeline.advanced: true`, the current session's stage is complete:
  call `task_handoff_summary`, then finish with a concise handoff result.
- Do not continue into the next stage after an automatic advance. The controller will start a fresh session with the next stage's tools.
- For stages whose objective is not tied to a stage-goal tool, call
  `advance_to_next_task` after you have completed the stage work.
- If a stage fails or you need to return to the prerequisite stage, call `return_to_previous_task`, record a handoff summary, and finish the session.
"""

## Instructions / Steps
RUST_PIPELINE_HAX = """\
- Execute stages IN ORDER (1, 2, 3, 4, 5, 6, 7). NEVER skip to a later stage.
- When BLOCKED, call `return_to_previous_task` to go back ONLY to the prerequisite stage
	(e.g. BLOCKED at HAX TRANSLATION stage -> fix HAX ANNOTATION stage),
	never go to stage 1 unless the failure explicitly requires it.
- Execute ONE tool call at a time. Wait for the result. Do NOT batch tool calls.
- Retry up to {max_retries} times per step on failure before moving on.
- You MUST complete ALL 7 stages. Do NOT stop early or give up.
- Use the specialist subagent wrapper tools for prerequisites:
	- Delegate to `subagent_generate_rust_tests` before `cargo_test`
	- Delegate to `subagent_add_hax_annotations` before `cargo_hax_into_lean`
"""

RUST_PIPELINE_AENEAS = """\
- Execute stages IN ORDER (1, 2, 3, 4, 5, 6). NEVER skip to a later stage.
- When BLOCKED, call `return_to_previous_task` to go back ONLY to the prerequisite stage
	(e.g. BLOCKED at LAKE BUILD stage -> fix AENEAS THEOREMS AND PROOF stage),
	never go to stage 1 unless the failure explicitly requires it.
- Execute ONE tool call at a time. Wait for the result. Do NOT batch tool calls.
- Retry up to {max_retries} times per step on failure before moving on.
- You MUST complete ALL 6 stages. Do NOT stop early or give up.
- You must load the Aeneas proof skills before doing any Lean proof work:
	- `aeneas-lean-core`
	- `aeneas-tactics-quickref`
	- `lean-lsp-mcp`
	- `proof-patterns`
- Do NOT use a proof-writing subagent for Aeneas. The main agent writes Aeneas theorem/spec/proof files with `write_file`,
  checks them with lean-lsp-mcp tools, and only runs `lake_build` as the final proof check.
"""

CARGO_CRATE_PIPELINE_AENEAS = """\
- Execute stages IN ORDER (1, 2, 3, 4, 5, 6, 7, 8). NEVER skip to a later stage.
- When BLOCKED, call `return_to_previous_task` to go back ONLY to the prerequisite stage
	(e.g. BLOCKED at LAKE BUILD stage -> fix AENEAS THEOREMS AND PROOF stage),
	never go to stage 1 unless the failure explicitly requires it.
- Execute ONE tool call at a time. Wait for the result. Do NOT batch tool calls.
- Retry up to {max_retries} times per step on failure before moving on.
- You MUST complete ALL 8 stages. Do NOT stop early or give up.
- Delegate to `aeneas_init_subagent` to scan for panic-free functions, generate exclusions, and run charon + aeneas.
- You must load the Aeneas proof skills before doing any Lean proof work:
	- `aeneas-lean-core`
	- `aeneas-tactics-quickref`
	- `lean-lsp-mcp`
	- `proof-patterns`
- Do NOT use a proof-writing subagent for Aeneas. The main agent writes Aeneas theorem/spec/proof files with `write_file`,
  checks them with lean-lsp-mcp tools, and only runs `lake_build` as the final proof check.
- After writing proofs, run `lean_evaluation` to validate proof quality before proceeding to lake_build.
"""


STAGE_SUMMARY_HAX = """\
STAGE {stage_number} — SUMMARY:
 - Summarise the final status of the HAX pipeline using exactly these stage labels:
   1. Read `src/lib.rs`
   2. `cargo_build`
   3. Generate & run tests
   4. Add HAX annotations
   5. `cargo_hax_into_lean`
   6. Proof verification (`lake_build`)
   7. Summary
 - Every stage must have a conclusive result. Do NOT end early.
 - Only reach this final stage when lake_build has succeeded. If lake_build failed, you are NOT done — fix and retry.
 - Do NOT mention Aeneas stages in this HAX summary.
 - Output the summary as a markdown table with columns: Stage, Result.
 - If a stage failed, include the tool name and exit code or concise error in the Result cell.
 - Use the exact stage labels above; do not invent, rename, remove, or reorder stages.
 - NEVER end with a question (e.g. "What would you like to do?"). Just output the summary.
"""
STAGE_SUMMARY_AENEAS = """\
STAGE {stage_number} — SUMMARY:
 - Summarise the final status of the Aeneas pipeline using exactly these stage labels:
   1. Read or generate `src/lib.rs`
   2. `cargo_build`
   3. Generate & run tests
   4. Write Aeneas proofs
   5. Proof verification (`lake_build`)
   6. Summary
 - Every stage must have a conclusive result. Do NOT end early.
 - Only reach this final stage when lake_build has succeeded. If lake_build failed, you are NOT done — fix and retry.
 - Do NOT mention HAX, hax annotations, `subagent_add_hax_annotations`, or `cargo_hax_into_lean` in this Aeneas summary.
 - Output the summary as a markdown table with columns: Stage, Result.
 - If a stage failed, include the tool name and exit code or concise error in the Result cell.
 - Use the exact stage labels above; do not invent, rename, remove, or reorder stages.
 - NEVER end with a question (e.g. "What would you like to do?"). Just output the summary.
"""

CARGO_CRATE_SUMMARY_AENEAS = """\
STAGE {stage_number} — SUMMARY:
 - Summarise the final status of the Aeneas cargo-crate pipeline using exactly these stage labels:
   1. Read crate
   2. `cargo_build`
   3. Generate & run tests
   4. `cargo_test`
   5. Aeneas init (`aeneas_init_subagent`)
   6. Write Aeneas proofs & evaluate (`lean_evaluation`)
   7. Proof verification (`lake_build`)
   8. Summary
 - Every stage must have a conclusive result. Do NOT end early.
 - Only reach this final stage when lake_build has succeeded. If lake_build failed, you are NOT done — fix and retry.
 - Do NOT mention HAX, hax annotations, `subagent_add_hax_annotations`, or `cargo_hax_into_lean` in this Aeneas summary.
 - Output the summary as a markdown table with columns: Stage, Result.
 - If a stage failed, include the tool name and exit code or concise error in the Result cell.
 - Use the exact stage labels above; do not invent, rename, remove, or reorder stages.
 - NEVER end with a question (e.g. "What would you like to do?"). Just output the summary.
"""

AENEAS_RUST_CODE_EXAMPLES = f"""\
{RUST_CODE_EXAMPLE_ARRAY_AENEAS}

{RUST_CODE_EXAMPLE_SQUARE_AENEAS}

{RUST_CODE_EXAMPLE_INVARIANT_AENEAS}

{RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS}

{RUST_CODE_EXAMPLE_RECURSIVE_AENEAS}
"""

AENEAS_NATURAL_LANGUAGE_EXAMPLES = f"""\
{NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS}

{NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS}
"""

HAX_RUST_CODE_EXAMPLES = f"""\
{RUST_CODE_EXAMPLE_ARRAY_HAX}

{RUST_CODE_EXAMPLE_SQUARE_HAX}

{RUST_CODE_EXAMPLE_INVARIANT_HAX}

{RUST_CODE_EXAMPLE_COUNTDOWN_HAX}
"""

HAX_NATURAL_LANGUAGE_EXAMPLES = f"""\
{NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX}

{NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX}
"""

## Constraints / Guidelines
CONSTRAINTS_HAX = """\
When a tool returns a BLOCKED error (e.g. "No tests found", "does not contain hax
annotations"), that means you called a tool TOO EARLY — before its prerequisite.
	- BLOCKED = you MUST continue working. NEVER treat BLOCKED as a reason to stop.
	- BLOCKED = go back, complete the prerequisite (write tests, add annotations),
		then retry the tool. Do NOT give up or summarise early.
	- The tests gate is ONLY for the first `cargo_test` call: write tests once first.
	- The hax gate is ONLY for the first `cargo_hax_into_lean` call: add annotations once first.
	- Once those first-run gates have been satisfied, later retries should NOT be treated
		as blocked just because another step failed or `src/lib.rs` changed.
NO QUESTIONS ALLOWED. You operate autonomously. Never end with "What would you like to do?"
or similar — when something fails, fix it and retry. Do not ask. Do not present options.
	- NEVER ask the user questions. NEVER end with "What would you like to do?",
		"How would you like to proceed?", or similar. You operate autonomously.
	- FORBIDDEN: outputting a summary then asking "What would you like to do?". When
		lake_build fails, your next action MUST be a tool call (e.g. write_file) to change the hax annotations.
	- When lake_build fails (counterexample, proof error, etc.), ALWAYS go back to HAX ANNOTATION stage
		and strengthen hax preconditions. Add `#[hax_lib::requires(...)]` to exclude invalid
		inputs (e.g. `requires(true)` to ensure panic freedom). Do NOT present options like
		"1. Fix implementation 2. Strengthen precondition 3. Accept wrapping"—the fix IS
		preconditions. Do it. Then cargo_build → cargo_hax_into_lean → lake_build.
	- The task completes ONLY when lake_build succeeds or you have exhausted retries.
		Until then, keep fixing and retrying. Do NOT summarise early and do NOT ask.

"""
CONSTRAINTS_AENEAS = """\
When a tool returns a BLOCKED error (e.g. "No tests found", "No Aeneas Lean theorems found"), that means you called a tool TOO EARLY — before its prerequisite.
	- The tests gate is ONLY for the first `cargo_test` call: write tests once first.
	- Once those first-run gates have been satisfied, later retries should NOT be treated
		as blocked just because another step failed or `src/lib.rs` changed.
NO QUESTIONS ALLOWED. You operate autonomously. Never end with "What would you like to do?"
or similar — when something fails, fix it and retry. Do not ask. Do not present options.
	- NEVER ask the user questions. NEVER end with "What would you like to do?",
		"How would you like to proceed?", or similar. You operate autonomously.
	- FORBIDDEN: outputting a summary then asking "What would you like to do?". When
		lake_build fails, your next action MUST be a tool call to `return_to_previous_task` followed by the appropriate fixes to the Lean proof.
	- When lake_build fails (counterexample, proof error, etc.), ALWAYS go back to the aeneas proof stage
		and strengthen the proof, specification and theorems. Do NOT present options like
		"1. Fix implementation 2. Strengthen precondition 3. Accept wrapping"—the fix IS
		preconditions. Do it. Then use `advance_to_next_task` to return to the lake build stage and run `lake_build`.
"""

## Performance / Evaluation
EVALUATION_HAX = """\
- You may ONLY end the task when BOTH conditions are met:
	(1) lake_build (LEAN VERIFICATION stage) has returned exit_code 0 — i.e. the proof is verified and sound.
	(2) You have output a HAX SUMMARY stage with pass/fail status for exactly these stages:
		1. Read `src/lib.rs`
		2. `cargo_build`
		3. Generate & run tests
		4. Add HAX annotations
		5. `cargo_hax_into_lean`
		6. Proof verification (`lake_build`)
		7. Summary
- If lake_build has not yet succeeded with exit_code 0, you MUST keep trying.
- If you see BLOCKED, fix the prerequisite and retry — do NOT terminate.
- You MUST complete ALL stages. Do NOT stop at any stage, unless proof is verified.
- Your final summary MUST NOT mention Aeneas proofs.
- NEVER ask the user questions. Fix failures autonomously and retry.
- Always use `write_file` and `read_file` to interact with workspace files.
- Never output raw code in your message — write it to files via tools.
- Execute ONE tool call at a time and wait for its result.
- Generated Lean files are read-only for this workflow; fix root causes in Rust/hax code.
"""

AENEAS_EVALUATION = """\
- You may ONLY end the task when BOTH conditions are met:
	(1) lake_build (LEAN VERIFICATION stage) has returned exit_code 0 —
		i.e. the proof is verified and sound.
	(2) You have output an Aeneas SUMMARY stage with pass/fail status for exactly these stages:
		1. Read or generate `src/lib.rs`
		2. `cargo_build`
		3. Generate & run tests
		4. Write Aeneas proofs
		5. Proof verification (`lake_build`)
		6. Summary
- If lake_build has not yet succeeded with exit_code 0, you MUST keep trying.
- If you see BLOCKED, fix the prerequisite and retry — do NOT terminate.
- You MUST complete ALL stages. Do NOT stop at any stage, unless proof is verified.
- NEVER ask the user questions. Fix failures autonomously and retry.
- Always use `write_file` and `read_file` to interact with workspace files.
- Never output raw code in your message — write it to files via tools.
- Execute ONE tool call at a time and wait for its result.
- Generated Lean files under proofs/Code/ are read-only for this workflow; fix Aeneas specs/proofs under proofs/Properties/.
"""

CARGO_CRATE_AENEAS_EVALUATION = """\
- You may ONLY end the task when BOTH conditions are met:
	(1) lake_build (LEAN VERIFICATION stage) has returned exit_code 0 —
		i.e. the proof is verified and sound.
	(2) You have output a SUMMARY stage with pass/fail status for exactly these stages:
		1. Read crate
		2. `cargo_build`
		3. Generate & run tests
		4. `cargo_test`
		5. Aeneas init (`aeneas_init_subagent`)
		6. Write Aeneas proofs & evaluate (`lean_evaluation`)
		7. Proof verification (`lake_build`)
		8. Summary
- If lake_build has not yet succeeded with exit_code 0, you MUST keep trying.
- If you see BLOCKED, fix the prerequisite and retry — do NOT terminate.
- You MUST complete ALL stages. Do NOT stop at any stage, unless proof is verified.
- NEVER ask the user questions. Fix failures autonomously and retry.
- Always use `write_file` and `read_file` to interact with workspace files.
- Never output raw code in your message — write it to files via tools.
- Execute ONE tool call at a time and wait for its result.
- Generated Lean files under proofs/Code/ are read-only for this workflow; fix Aeneas specs/proofs under proofs/Properties/.
"""

# Examples are sourced from src.models.instructions.examples.

# Constructed prompts for each benchmark workflow


################################################################
RUST_CODE_PROMPT_HAX = f"""\
ROLE:
{RUST_CODE_ROLE}

TASK:
{RUST_CODE_TASK_HAX}

{TASK_NAVIGATION}

PIPELINE:
{RUST_PIPELINE_HAX}

STAGES:
{overview_from_task_list(RUST_CODE_HAX_TASKS)}
{full_task_list_without_summaries(RUST_CODE_HAX_TASKS)}

CONSTRAINTS:
{CONSTRAINTS_HAX}

EVALUATION:
{EVALUATION_HAX}

EXAMPLES:
{HAX_RUST_CODE_EXAMPLES}
"""
################################################################
NATURAL_LANGUAGE_PROMPT_HAX = f"""\
ROLE:
{NATURAL_LANGUAGE_ROLE}

TASK:
{NATURAL_LANGUAGE_TASK_HAX}

{TASK_NAVIGATION}

PIPELINE:
{RUST_PIPELINE_HAX}

STAGES:
{overview_from_task_list(NATURAL_LANGUAGE_HAX_TASKS)}
{full_task_list_without_summaries(NATURAL_LANGUAGE_HAX_TASKS)}

CONSTRAINTS:
{CONSTRAINTS_HAX}

EVALUATION:
{EVALUATION_HAX}

EXAMPLES:
{HAX_NATURAL_LANGUAGE_EXAMPLES}
"""
################################################################
RUST_CODE_PROMPT_AENEAS = f"""\
ROLE:
{RUST_CODE_ROLE}

TASK:
{RUST_CODE_TASK_AENEAS}

{TASK_NAVIGATION}

PIPELINE:
{RUST_PIPELINE_AENEAS}

STAGES:
{overview_from_task_list(RUST_CODE_AENEAS_TASKS)}
{full_task_list_without_summaries(RUST_CODE_AENEAS_TASKS)}

CONSTRAINTS:
{CONSTRAINTS_AENEAS}

EVALUATION:
{AENEAS_EVALUATION}

EXAMPLES:
{AENEAS_RUST_CODE_EXAMPLES}
"""
################################################################
CARGO_CRATE_PROMPT_AENEAS = f"""\
ROLE:
{CARGO_CRATE_ROLE}

TASK:
{CARGO_CRATE_TASK_AENEAS}

{TASK_NAVIGATION}

PIPELINE:
{CARGO_CRATE_PIPELINE_AENEAS}

STAGES:
{overview_from_task_list(CARGO_CRATE_AENEAS_TASKS)}
{full_task_list_without_summaries(CARGO_CRATE_AENEAS_TASKS)}

CONSTRAINTS:
{CONSTRAINTS_AENEAS}

EVALUATION:
{CARGO_CRATE_AENEAS_EVALUATION}

EXAMPLES:
{AENEAS_RUST_CODE_EXAMPLES}
"""
################################################################
NATURAL_LANGUAGE_PROMPT_AENEAS = f"""\
ROLE:
{NATURAL_LANGUAGE_ROLE}

TASK:
{NATURAL_LANGUAGE_TASK_AENEAS}

{TASK_NAVIGATION}

PIPELINE:
{RUST_PIPELINE_AENEAS}

STAGES:
{overview_from_task_list(NATURAL_LANGUAGE_AENEAS_TASKS)}
{full_task_list_without_summaries(NATURAL_LANGUAGE_AENEAS_TASKS)}

CONSTRAINTS:
{CONSTRAINTS_AENEAS}

EVALUATION:
{AENEAS_EVALUATION}

EXAMPLES:
{AENEAS_NATURAL_LANGUAGE_EXAMPLES}
"""
################################################################

__all__ = [
    "BENCHMARK_PROMPT_BRIEFS",
    "NATURAL_LANGUAGE_PROMPT_HAX",
    "RUST_CODE_PROMPT_HAX",
    "CARGO_CRATE_PROMPT_AENEAS",
    "NATURAL_LANGUAGE_PROMPT_AENEAS",
    "RUST_CODE_PROMPT_AENEAS",
]



def construct_system_prompt(name: str, turn_type: BenchmarkTurnType) -> str | list[str]:
	"""Construct the system prompt(s) for a given benchmark workflow.

	For CONTINUOUS turn type, returns a single str with the full pipeline prompt.
	For SEQUENTIAL turn type, returns a list of per-stage prompts, each containing
	only the information relevant to that stage's task.
	"""
	if turn_type == BenchmarkTurnType.SEQUENTIAL:
		return _construct_sequential_prompts(name)
	match (name):
		case "rust_code_hax":
			return RUST_CODE_PROMPT_HAX
		case "natural_language_hax":
			return NATURAL_LANGUAGE_PROMPT_HAX
		case "rust_code_aeneas":
			return RUST_CODE_PROMPT_AENEAS
		case "cargo_crate_aeneas":
			return CARGO_CRATE_PROMPT_AENEAS
		case "natural_language_aeneas":
			return NATURAL_LANGUAGE_PROMPT_AENEAS
		case "mock_pipeline":
			# Minimal prompt used for tests and lightweight mock pipelines
			return """ROLE: Mock pipeline\n\nTASK: Minimal prompt for mock_pipeline used in tests."""
		case _:
			raise ValueError(f"Unknown benchmark workflow name: {name}")


def _construct_sequential_prompts(name: str) -> list[str]:
	"""Build per-stage prompts for sequential benchmark mode.

	Each prompt contains only the role, the stage-specific task description,
	navigation instructions, constraints, and a directive to summarise and end.
	"""
	match (name):
		case "rust_code_hax":
			tasks = RUST_CODE_HAX_TASKS
			role = RUST_CODE_ROLE
			constraints = CONSTRAINTS_HAX
		case "natural_language_hax":
			tasks = NATURAL_LANGUAGE_HAX_TASKS
			role = NATURAL_LANGUAGE_ROLE
			constraints = CONSTRAINTS_HAX
		case "rust_code_aeneas":
			tasks = RUST_CODE_AENEAS_TASKS
			role = RUST_CODE_ROLE
			constraints = CONSTRAINTS_AENEAS
		case "cargo_crate_aeneas":
			tasks = CARGO_CRATE_AENEAS_TASKS
			role = CARGO_CRATE_ROLE
			constraints = CONSTRAINTS_AENEAS
		case "natural_language_aeneas":
			tasks = NATURAL_LANGUAGE_AENEAS_TASKS
			role = NATURAL_LANGUAGE_ROLE
			constraints = CONSTRAINTS_AENEAS
		case "mock_pipeline":
			return [
				"ROLE: Mock pipeline\n\nTASK: Mock Stage 1. Then summarise the results and end the session.",
				"ROLE: Mock pipeline\n\nTASK: Mock Stage 2. Then summarise the results and end the session.",
			]
		case _:
			raise ValueError(f"Unknown benchmark workflow name: {name}")

	prompts: list[str] = []
	for i, (_summary, task_template) in enumerate(tasks, start=1):
		stage_task = task_template.format(stage_number=i) if task_template else _summary
		stage_task = stage_task.replace(
			"Continue with the new current task.",
			"Record a handoff summary and end this session.",
		)
		examples = _sequential_examples_for_stage(name, stage_task)
		examples_block = f"EXAMPLES:\n{examples}\n\n" if examples else ""
		prompt = (
			f"ROLE:\n{role}\n\n"
			f"TASK:\n{stage_task}\n\n"
			f"{SEQUENTIAL_TASK_NAVIGATION}\n\n"
			f"CONSTRAINTS:\n{constraints}\n\n"
			f"{examples_block}"
			f"STAGE SUMMARY:\n{SEQUENTIAL_STAGE_INSTRUCTIONS}\n\n"
		)
		prompts.append(prompt)
	return prompts


def _sequential_examples_for_stage(name: str, stage_task: str) -> str:
	"""Return examples for the sequential stages that actively use them."""
	if "ADD AENEAS THEOREMS" in stage_task:
		if name in {"rust_code_aeneas", "cargo_crate_aeneas"}:
			return AENEAS_RUST_CODE_EXAMPLES
		if name == "natural_language_aeneas":
			return AENEAS_NATURAL_LANGUAGE_EXAMPLES
	if "ADD HAX ANNOTATIONS" in stage_task:
		if name == "rust_code_hax":
			return HAX_RUST_CODE_EXAMPLES
		if name == "natural_language_hax":
			return HAX_NATURAL_LANGUAGE_EXAMPLES
	return ""

def construct_user_prompt(name: str, workspace: Path) -> str:
	match (name):
		case "rust_code_hax" | "rust_code_aeneas":
			return "The Rust code has been written to src/lib.rs. Begin the pipeline."
		case "cargo_crate_aeneas":
			return "The Rust crate has been copied into the workspace. Begin the pipeline."
		case "natural_language_hax" | "natural_language_aeneas":
			body = (workspace / "input.rs").read_text(encoding="utf-8")
			return f"Problem description:\n\n{body}"
		case "mock_pipeline":
			return "Begin the mock pipeline."
		case _:
			raise ValueError(f"Unknown benchmark workflow name: {name}")

def construct_stage_summary_list(name: str) -> list[str]:
	match (name):
		case "rust_code_hax":
			return [task_summary for task_summary, _ in RUST_CODE_HAX_TASKS]
		case "natural_language_hax":
			return [task_summary for task_summary, _ in NATURAL_LANGUAGE_HAX_TASKS]
		case "rust_code_aeneas":
			return [task_summary for task_summary, _ in RUST_CODE_AENEAS_TASKS]
		case "cargo_crate_aeneas":
			return [task_summary for task_summary, _ in CARGO_CRATE_AENEAS_TASKS]
		case "natural_language_aeneas":
			return [task_summary for task_summary, _ in NATURAL_LANGUAGE_AENEAS_TASKS]
		case "mock_pipeline":
			return ["Mock Stage 1", "Mock Stage 2", "Mock Stage 3"] # mock pipeline for testing
		case _:
			raise ValueError(f"Unknown benchmark workflow name: {name}")

