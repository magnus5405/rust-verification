## Task list
from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_HAX_ANNOTATIONS, STAGE_CARGO_BUILD_RUST_CODE, STAGE_CARGO_HAX_INTO_LEAN, STAGE_CARGO_TEST_RUST_CODE, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_HAX, STAGE_READ_CODE


RUST_CODE_HAX_TASKS: list[ tuple[str, str]] = [
	("Read `src/lib.rs` with `read_file`.",
       STAGE_READ_CODE),
	("Run `cargo_build` to verify it compiles. If it fails, end the session and summarise the result",
       STAGE_CARGO_BUILD_RUST_CODE),
       ("Generate unit and property tests with `subagent_generate_rust_tests` (parallel subagents) and review/improve them with `write_file`. Then run `cargo_test` so both suites pass. If it fails, fix tests and retry.",
       STAGE_GENERATE_UNIT_TESTS),
	("Run `cargo_test` to verify that all tests pass. If it fails, fix tests and retry.",
       STAGE_CARGO_TEST_RUST_CODE),
	("Add hax annotations with `subagent_add_hax_annotations` and review/improve them with `write_file`. Then run `cargo_build` to verify. If it fails, fix annotations and retry.",
       STAGE_ADD_HAX_ANNOTATIONS),
       ("Run `cargo_build` to verify the code with hax annotations compiles. If it fails, fix annotations and retry.",
        STAGE_CARGO_BUILD_RUST_CODE),
	("Run `cargo_hax_into_lean` to translate Rust+hax to Lean. If it returns BLOCKED, add hax annotations first. If it fails, adjust annotations and retry.",
       STAGE_CARGO_HAX_INTO_LEAN),
	("Run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs. If it fails, ALWAYS go back to HAX ANNOTATION stage and strengthen hax preconditions in src/lib.rs. Then cargo_build → cargo_hax_into_lean → lake_build. Do NOT summarise. Do NOT present options. Do NOT ask \"What would you like to do?\". The fix IS preconditions—do it.",
       STAGE_LEAN_VERIFICATION_HAX),
	("Summarise the result and end the session",
       "")
]