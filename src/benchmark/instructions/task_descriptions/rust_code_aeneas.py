from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_AENEAS_PROOF, STAGE_CARGO_BUILD_RUST_CODE, STAGE_CARGO_TEST, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_AENEAS, STAGE_READ_CODE

RUST_CODE_AENEAS_TASKS: list[ tuple[str, str]] = [
	("Read `src/lib.rs` with `read_file`.",
	   STAGE_READ_CODE),
	("Run `cargo_build` to verify that the code compiles.",
	   STAGE_CARGO_BUILD_RUST_CODE),
	("Generate unit and property tests by delegating with `subagent_generate_rust_tests` to test-writing subagents, then review/improve them with `write_file`. The Rust source is read-only; only edits to the test files are allowed to complete this stage.",
	   STAGE_GENERATE_UNIT_TESTS),
    ("Run `cargo_test` to verify that all tests pass. If it fails, return to the previous stage to fix the tests. The Rust source is read-only, and you can't edit the tests in this stage. You must return to the previous stage if the tests do not pass.",
       STAGE_CARGO_TEST),
	("Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), then complete the generated Aeneas proof skeletons by writing Lean code theorems, and specifications. The Rust source is read-only; only edits to the Aeneas proof/spec files are allowed to complete this stage. Use lean-lsp-mcp to get the status of the missing proof goals as you iterate on the proofs. When all proofs are complete, run `lean_evaluation` to validate proof quality.",
	   STAGE_ADD_AENEAS_PROOF),
	("After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs one final time. If it fails, use `return_to_previous_task` to return to the Aeneas proof stage, review and improve the theorems, specifications, and proofs, and then retry the verification.",
	   STAGE_LEAN_VERIFICATION_AENEAS),
	("Summarise the results of the entire process, including any remaining proof obligations or limitations of the verification. Then end the session.",
      "")
]
