from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_AENEAS_PROOF, STAGE_CARGO_BUILD_RUST_CODE, STAGE_CARGO_TEST, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_AENEAS, STAGE_READ_CODE

RUST_CODE_AENEAS_TASKS: list[ tuple[str, str]] = [
	("Read `src/lib.rs` with `read_file`.",
	   STAGE_READ_CODE),
	("Run `cargo_build` to verify it that the code compiles.",
	   STAGE_CARGO_BUILD_RUST_CODE),
	("Generate unit and property tests by delegating with `task` to `rust-test-writer` and `rust-property-test-writer`, then review/improve them with `write_file`.",
	   STAGE_GENERATE_UNIT_TESTS),
    ("Run `cargo_test` to verify that all tests pass. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the tests.",
       STAGE_CARGO_TEST),
	("Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), then complete the generated Aeneas proof skeletons by writing Lean code theorems, and specifications. Use lean-lsp-mcp to get the status of the missing proof goals as you iterate on the proofs.",
	   STAGE_ADD_AENEAS_PROOF),
	("After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs one final time. If it fails, use `return_to_previous_task` to return to the Aeneas proof stage, review and improve the theorems, specifications, and proofs, and then retry the verification.",
	   STAGE_LEAN_VERIFICATION_AENEAS),
	("Summarise the results of the entire process, including any remaining proof obligations or limitations of the verification. Then end the session.",
      "")
]
