## Task list
from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_HAX_ANNOTATIONS, STAGE_CARGO_BUILD_RUST_CODE, STAGE_CARGO_HAX_INTO_LEAN, STAGE_CARGO_TEST_RUST_CODE, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_HAX, STAGE_READ_CODE


RUST_CODE_HAX_TASKS: list[ tuple[str, str]] = [
	("Read `src/lib.rs` with `read_file`.",
       STAGE_READ_CODE),
	("Run `cargo_build` to verify it compiles. If it fails, end the session and summarise the result",
       STAGE_CARGO_BUILD_RUST_CODE),
       ("Generate unit and property tests by delegating with `subagent_generate_rust_tests` to test-writing subagents, then review/improve them with `write_file`. The Rust source is read-only; only edits to the test files are allowed to complete this stage. Then run `cargo_test` so both suites pass. If it fails, fix tests and retry.",
       STAGE_GENERATE_UNIT_TESTS),
	("Run `cargo_test` to verify that all tests pass. If it fails, return to the previous stage to fix the tests. The Rust source is read-only, and you can't edit the tests in this stage. You must return to the previous stage if the tests do not pass.",
       STAGE_CARGO_TEST_RUST_CODE),
       ("Add hax annotations by delegating with `subagent_add_hax_annotations` to a hax-annotation subagent, then review/improve them with `write_file`. The Rust source is read-only; only edits to hax annotation/spec files are allowed to complete this stage.",
       STAGE_ADD_HAX_ANNOTATIONS),
       ("Run `cargo_build` to verify the code with hax annotations compiles. If it fails, use `return_to_previous_task` to go back to the hax-annotation stage and adjust the hax annotations.",
        STAGE_CARGO_BUILD_RUST_CODE),
	("Run `cargo_hax_into_lean` to translate Rust+hax to Lean. If it fails, use `return_to_previous_task` to go back to the hax-annotation stage, adjust the hax annotations, and retry.",
       STAGE_CARGO_HAX_INTO_LEAN),
       ("Run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs. If it fails, ALWAYS call `return_to_previous_task` to go back to the hax-annotation stage and adjust the hax specifications in src/lib.rs.",
       STAGE_LEAN_VERIFICATION_HAX),
	("Summarise the result and end the session",
       "")
]
