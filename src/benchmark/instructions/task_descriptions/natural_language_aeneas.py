from src.benchmark.instructions.task_descriptions.common import STAGE_ADD_AENEAS_PROOF, STAGE_CARGO_BUILD, STAGE_GENERATE_UNIT_TESTS, STAGE_LEAN_VERIFICATION_AENEAS
from src.benchmark.instructions.task_descriptions.common import STAGE_GENERATE_CODE

NATURAL_LANGUAGE_AENEAS_TASKS: list[tuple[str, str]] = [
    ("Generate Rust code from the natural-language description and write it to `src/lib.rs` with `write_file`.", "Generate Rust code from the natural-language description and write it to `src/lib.rs` with `write_file`.",
     	STAGE_GENERATE_CODE)
	("Run `cargo_build` to verify it compiles. If it fails, read errors, adjust code with `write_file`, and retry.", "Run `cargo_build` to verify it compiles. If it fails, read errors, adjust code with `write_file`, and retry.",
     	STAGE_CARGO_BUILD)
	("Generate unit and property tests with `subagent_generate_rust_tests` (parallel subagents) and review/improve them with `write_file`. Then run `cargo_test` so both suites pass. If it fails, fix code or tests and retry.", "Generate unit and property tests with `subagent_generate_rust_tests` (parallel subagents) and review/improve them with `write_file`. Then run `cargo_test` so both suites pass. If it fails, fix code or tests and retry.",
        STAGE_GENERATE_UNIT_TESTS)
	("Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), then complete the generated Aeneas proof skeletons by writing Lean code theorems, and specifications.", "Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), then complete the generated Aeneas proof skeletons by writing Lean code theorems, and specifications. Use lean-lsp-mcp to get the status of the missing proof goals as you iterate on the proofs.",
  		STAGE_ADD_AENEAS_PROOF)
	("After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs one final time, and summarise the results.", "After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir=\"proofs\") to verify the Lean proofs one final time.",
    	STAGE_LEAN_VERIFICATION_AENEAS)
    ("Summarise the results of the entire process, including any remaining proof obligations or limitations of the verification.", "Summarise the results of the entire process, including any remaining proof obligations or limitations of the verification. Then end the session.",
        "")
]