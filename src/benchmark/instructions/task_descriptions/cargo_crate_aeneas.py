from src.benchmark.instructions.task_descriptions.common import (
    STAGE_ADD_AENEAS_PROOF,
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
        "Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), identify the crate's public functions that can panic, then write Lean theorems, specifications, and proofs only for those panic-capable functions. Use lean-lsp-mcp to inspect missing proof goals as you iterate.",
        STAGE_ADD_AENEAS_PROOF,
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
