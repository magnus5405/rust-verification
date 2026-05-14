from src.benchmark.instructions.task_descriptions.common import (
    STAGE_CARGO_BUILD_RUST_CODE,
    STAGE_CARGO_TEST,
    STAGE_GENERATE_UNIT_TESTS,
    STAGE_LEAN_VERIFICATION_AENEAS,
)

STAGE_READ_CRATE = """\
STAGE {stage_number} — READ CRATE:
 - Inspect the crate layout. Start with `Cargo.toml`, then read `src/lib.rs` and any public modules it declares.
 - Understand the public API and the relationships between modules before generating tests or proofs.
 - A successful read automatically advances the pipeline. Continue with the new current task.
"""

STAGE_ADD_AENEAS_PANIC_PROOFS = """\
STAGE {stage_number} — ADD AENEAS THEOREMS SPECIFICATIONS AND PROOFS:
 - FIRST load the Aeneas skills in the main agent with the `skill` tool:
   `aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, and `proof-patterns`.
 - Before writing any theorem, inspect the entire crate: `Cargo.toml`, `src/lib.rs`, public module files, and callees reached from public functions.
 - Identify the public functions that can actually panic through their own bodies or callees, including indexing, unwrap/expect, arithmetic overflow, explicit panic/assert, remove on an invalid index, division by zero, or other partial operations.
 - When `proofs/aeneas_panic_targets.json` exists, use it as the proof target list. Add a function absent from that file only if you discover a real panic path the heuristic missed.
 - Write Aeneas specification theorems, with relevant preconditions and postconditions, only for the panic-capable public functions.
 - Do NOT write Aeneas panic-freedom theorems for functions that cannot panic, even if Aeneas generated monadic-looking Lean code for them.
 - Use lean-lsp-mcp to check the status of the proof goals as you work on the proofs.
 - Review and improve the generated theorems, specifications, and proofs as needed, including strengthening or simplifying assumptions, refining postconditions, and adding any missing loop invariants, recursive specifications, or termination arguments.
 - Do NOT call or create a subagent to write Aeneas proofs. The main agent owns this proof work.
 - When the MCP server reports that all proof obligations for the selected panic-capable functions are discharged, proceed to the next stage with `advance_to_next_task`.
"""

CARGO_CRATE_AENEAS_TASKS: list[tuple[str, str]] = [
    (
        "Read `Cargo.toml`, `src/lib.rs`, and relevant public module files with `read_file`.",
        STAGE_READ_CRATE,
    ),
    (
        "Run `cargo_build` to verify that the full crate compiles.",
        STAGE_CARGO_BUILD_RUST_CODE,
    ),
    (
        "Generate unit and property tests for the crate's public API by delegating with `subagent-generate-rust-tests`, then review/improve them with `write_file`.",
        STAGE_GENERATE_UNIT_TESTS,
    ),
    (
        "Run `cargo_test` to verify that all crate tests pass. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the tests.",
        STAGE_CARGO_TEST,
    ),
    (
        "Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), inspect the entire crate for public functions that can actually panic, then write Lean theorems, specifications, and proofs only for those panic-capable functions. Read `proofs/aeneas_panic_targets.json` when it exists. Do not prove functions that cannot panic, even if Aeneas generated monadic-looking Lean for them.",
        STAGE_ADD_AENEAS_PANIC_PROOFS,
    ),
    (
        "After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs one final time. If it fails, use `return_to_previous_task` to return to the Aeneas proof stage, review and improve the theorems, specifications, and proofs, and then retry the verification.",
        STAGE_LEAN_VERIFICATION_AENEAS,
    ),
    (
        "Summarise the results of the entire crate verification process, including any remaining proof obligations or limitations. Then end the session.",
        "",
    ),
]
