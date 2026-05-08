from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_HAX_ANNOTATIONS, STAGE_CARGO_BUILD, STAGE_CARGO_HAX_INTO_LEAN, STAGE_CARGO_TEST, STAGE_GENERATE_CODE, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_HAX


NATURAL_LANGUAGE_HAX_TASKS: list[ tuple[str, str]] = [
	("Generate Rust code from the natural-language description and write it to `src/lib.rs` with `write_file`.",
       STAGE_GENERATE_CODE),
	("Run `cargo_build` to verify it compiles. If it fails, read the errors, return to the previous task with `return_to_previous_task`, and retry.",
       STAGE_CARGO_BUILD),
	("Generate unit and property tests by delegating with `subagent_generate_rust_tests` to `rust-test-writer` and `rust-property-test-writer`, then review/improve them with `write_file`.",
       STAGE_GENERATE_UNIT_TESTS),
       ("Run `cargo_test` to verify that the tests pass. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the tests.",
        STAGE_CARGO_TEST),
	("Add hax annotations by delegating with `subagent_add_hax_annotations` to a hax-annotation subagent, then review/improve them with `write_file`.",
       STAGE_ADD_HAX_ANNOTATIONS),
       ("Run `cargo_build` to verify the code with hax annotations compiles. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the hax annotations.",
        STAGE_CARGO_BUILD),
	("Run `cargo_hax_into_lean` to translate Rust+hax to Lean. If it returns BLOCKED, add hax annotations first. If it fails, return to the hax-annotation stage with `return_to_previous_task` and adjust the hax annotations.",
       STAGE_CARGO_HAX_INTO_LEAN),
       ("Run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs. If it fails, ALWAYS call `return_to_previous_task` to go back to the hax-annotation stage and adjust the hax specifications in src/lib.rs.",
       STAGE_LEAN_VERIFICATION_HAX),
	("Summarise the results and end the session.",
       "")
]
