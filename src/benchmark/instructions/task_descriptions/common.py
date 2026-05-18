STAGE_READ_CODE = """\
STAGE {stage_number} — READ CODE:
 - Use `read_file` (path="src/lib.rs") to read the provided code.
 - A successful read automatically advances the pipeline. Continue with the new current task.
"""

STAGE_GENERATE_CODE = """\
STAGE {stage_number} — GENERATE CODE:
 - Generate correct, idiomatic, safe Rust code that solves the problem defined by the natural-language description.
 - Write it to `src/lib.rs` using `write_file`.
 - A successful write automatically advances the pipeline. Continue with the new current task.
"""

STAGE_CARGO_BUILD = """\
STAGE {stage_number} — CARGO BUILD:
 - Run `cargo_build`. If exit_code != 0, use `return_to_previous_task` to return to the previous stage and adjust the code.
 - When cargo_build returns exit_code 0, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_CARGO_BUILD_RUST_CODE = """\
STAGE {stage_number} — CARGO BUILD:
 - Run `cargo_build`. If exit_code != 0, abort the session and summarise the results.
 - When cargo_build returns exit_code 0, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_GENERATE_UNIT_TESTS = """\
STAGE {stage_number} — GENERATE AND RUN TESTS:
 - FIRST use the `subagent_generate_rust_tests` tool to delegate baseline test generation to specialist subagents:
	- `rust-test-writer` writes unit tests in `tests/test_unit.rs`
	- `rust-property-test-writer` writes property tests in `tests/test_prop.rs`
 - Wait for both delegated agents to finish before continuing.
 - Then review and improve tests with `write_file` if needed.
 - For full-crate verification, `src/lib.rs` is only the entry point:
	- Inspect public module files and callees reached from public functions or methods.
	- Generate tests against the compiled library crate, not by including source files directly.
 - Split the two test suites by responsibility:
	- Unit tests in `tests/test_unit.rs` cover concrete examples, boundary cases, and expected panics.
	- Property tests in `tests/test_prop.rs` cover broad valid-domain invariants with bounded inputs.
 - NEVER write smoke tests, trivial pass-through tests, or tests that just
	call a function without asserting on the result.
	- VERIFY that tests returned by the subagents are not smoke tests,
	trivial pass-through tests, and fix them if they are.
 - Include `use <crate_name>::*;` and multiple test functions that:
	- Assert specific expected return values with `assert_eq!`
	- Assert properties with `prop_assert!` and `prop_assert_eq!`
	- Test edge cases and boundary conditions (e.g. 0, max values, empty inputs)
	- Test failure modes or invalid inputs where applicable
	- Cover ALL relevant public functions and methods in the crate
 - When both native agents finish successfully, the pipeline advances automatically.
   If you finish test writing manually and the pipeline has not advanced, call `advance_to_next_task`.
"""

STAGE_CARGO_TEST = """\
STAGE {stage_number} — CARGO TEST:
 - Run `cargo_test`. If exit_code != 0, use `return_to_previous_task` to return to a previous stage (Either code-writing or test-generation) and adjust the tests and/or code.
 - Do NOT proceed until cargo_test returns exit_code 0.
 - When all tests pass, the pipeline advances automatically. Continue with the new current task.
 """

STAGE_CARGO_TEST_RUST_CODE = """\
STAGE {stage_number} — CARGO TEST:
 - Run `cargo_test`. If exit_code != 0, use `return_to_previous_task` to return to the previous stage and adjust the tests.
 - Do NOT proceed until cargo_test returns exit_code 0.
 - When all tests pass, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_AENEAS_INIT = """\
STAGE {stage_number} — AENEAS PROOF SKELETON GENERATION:
 - Run the aeneas_init tool to generate Aeneas proof skeletons based on the Rust code in src/lib.rs. This will create corresponding Lean files under proofs/lean/src/aeneas/
 - Then run `advance_to_next_task` to proceed to the next stage.
"""

STAGE_ADD_AENEAS_PROOF = """\
STAGE {stage_number} — ADD AENEAS THEOREMS SPECIFICATIONS AND PROOF:
  - FIRST load the Aeneas skills in this order:
    1. `aeneas-lean-core`
    2. `lean-lsp-mcp`
    3. `proof-patterns`
    4. `aeneas-tactics-quickref`
 - Use the skills as follows:
  - Before writing any theorem statement, follow the "Spec before proof work" checklist from `aeneas-lean-core`.
  - For each target function, write a theorem that proves:
    - functional correctness, using a meaningful postcondition that describes the returned value and/or final state; and
    - panic freedom, using only the preconditions needed to rule out real panic or failure cases.
  - Do not add preconditions merely to make the proof easier; add them only when needed to avoid `Result.fail` or make the stated postcondition meaningful.
  - If the Rust function handles an input by returning an error/status value, describe that case in the postcondition instead of excluding it with a precondition.
  - Do not use `True` as the main postcondition for a correctness theorem when a meaningful functional postcondition can be expressed.
  - For every loop or recursive helper used by a target function, write the necessary helper spec first.
  - Loop specs must include explicit invariants strong enough to prove safety and the final postcondition.  
  - Recursive functions and while-loop encodings must include an explicit termination measure and decreasing proof. 
  - Consult `proof-patterns` for common proof structures.
  - Before editing a proof, use the workflow from `lean-lsp-mcp` to inspect the function body, result shape, and current goals.
  - When selecting tactics or getting stuck, consult `aeneas-tactics-quickref` and prefer its tactic order.
  - This stage is REQUIRED. You MUST add Aeneas specification theorems, with relevant preconditions and postconditions.  
   The preconditions must be strong enough to guarantee safe execution, and the postconditions must describe the returned value and/or resulting state.  
   These theorems must ensure that the function does not fail or panic under the stated preconditions, and that it satisfies the stated postconditions.
 - Use lean-lsp-mcp to check the status of the proof goals as you work on the proofs.
 - Review and improve the generated theorems, specifications, and proofs as needed, including strengthening or simplifying assumptions, 
  refining postconditions, and adding any missing loop invariants, recursive specifications, or termination arguments.
 - Do NOT call or create a subagent to write Aeneas proofs. The main agent owns this proof work.
 - When the MCP server reports that all proof obligations are discharged, proceed to the next stage with `advance_to_next_task`.

 - HANDLING AENEAS-GENERATED AXIOMS (external functions like `Vec::pop`, `Vec::push`, FFI, SIMD, etc):
   - Sometimes Aeneas cannot translate a Rust function and emits an axiom in the external Lean files.
     This is expected. The axiom is a placeholder declaration for an opaque function.
   - Aeneas emits an `axiom` for every external/opaque Rust function in `FunsExternal_Template.lean`
     (and similarly in `TypesExternal_Template.lean` for types). The generated `Funs.lean` and
     your proofs reference these names directly.
   - DO NOT delete, rename, or rewrite the axiom in the `_Template.lean` file. Removing it leaves
     dangling references in the generated code and breaks the build.
   - INSTEAD, write a hand-written Lean 4 `def` in `FunsExternal.lean` (or `TypesExternal.lean`)
     that models the external function closely enough for the proof you are doing.
     The model should use the SAME fully-qualified name, the SAME type signature, and the SAME
     `@[rust_fun "..."]` attribute as the template axiom.
   - Use the hand-written `def` in the proof by unfolding or simplifying it, for example
     `simp only [<qualified.name>]` or `unfold <qualified.name>`. The point is to expose concrete
     behavior so the remaining proof obligations can be solved by assumptions and tactics such as
     `agrind`, `scalar_tac`, or `grind`.
   - The template axiom stays in place. Proving safety is about adding the concrete Lean
     definitions needed by the current proof and finding the smallest precondition that rules out
     failure paths, not about removing or weakening generated axioms.

   Example — modelling `Vec::pop` to prove panic freedom of `VecStack::pop`:

   `FunsExternal_Template.lean` (leave as-is — DO NOT EDIT):
   ```lean
   @[rust_fun "alloc::vec::{{{{alloc::vec::Vec<@T>}}}}::pop"]
   axiom alloc.vec.Vec.pop
     {{{{T : Type}}}} (A : Type) :
     alloc.vec.Vec T → Result ((Option T) × (alloc.vec.Vec T))
   ```

   `FunsExternal.lean` (write the corresponding `def` with the SAME name, type, and attribute):
   ```lean
   @[rust_fun "alloc::vec::{{{{alloc::vec::Vec<@T>}}}}::pop"]
   def alloc.vec.Vec.pop
     {{{{T : Type}}}} (A : Type) :
     alloc.vec.Vec T → Result ((Option T) × (alloc.vec.Vec T)) :=
   fun v =>
     match v.val.getLast? with
     | none => .ok (none, v)
     | some x =>
       .ok (some x, ⟨v.val.dropLast, by
         have := v.property; simp [List.length_dropLast]; agrind⟩)
   ```

   Rust code under verification:
   ```rust
   pub struct VecStack {{{{
       data: Vec<i32>,
   }}}}

   impl VecStack {{{{
       pub fn pop(&mut self) -> i32 {{{{
           let n = self.data.len();
           let val = self.data[n - 1];
           self.data.pop();
           val
       }}}}
   }}}}
   ```

   Panic-freedom spec — note `simp only [alloc.vec.Vec.pop]` unfolds the hand-written `def`:
   ```lean
   @[step]
   theorem vecStack_pop_spec (self : stack_with_vec.VecStack) (h1 : self.data.len.val > 0) :
     stack_with_vec.VecStack.pop self ⦃ c => c.1.val = self.data[self.data.len.val - 1]! ⦄ := by
     unfold stack_with_vec.VecStack.pop
     step as ⟨ c, hc ⟩
     step as ⟨ c1, hc1 ⟩
     simp only [alloc.vec.Vec.pop]
     split
     simp
     agrind
     simp
     agrind
   ```
   Another example — modelling `core.mem.swap`:
   ```lean
   /- FunsExternal_Template.lean: leave as-is -/
   axiom core.mem.swap
     (T : Type) : T → T → State → Result (State × (T × T))

   /- FunsExternal.lean: add a concrete model for proofs to unfold -/
   def core.mem.swap
     (T : Type) : T → T → State → Result (State × (T × T)) :=
   fun x y s => .ok (s, (y, x))
   ```
If you are unsure which external Aeneas axioms need hand-written models, prioritize the functions that can panic.

Look at the Rust source code and identify every operation that may panic, for example:
- indexing, such as `vec[i]`
- `Vec::remove(i)`
- arithmetic overflow, depending on the type/operation

Then check the generated Lean files.

If a panicable Rust operation corresponds to an axiom in `FunsExternal_Template.lean`, you should provide a concrete Lean `def` for it in `FunsExternal.lean` with the same fully-qualified name and type signature.

If the panicable operation is already translated directly in `Funs.lean`, then you do not need to write an external model for it. Aeneas already generated the Lean code needed to reason about it.

In proofs, unfold the hand-written external model when needed, for example:

```lean
simp only [core.mem.swap]
```
unfold core.mem.swap
"""

STAGE_LEAN_VERIFICATION_AENEAS = """\
STAGE {stage_number} — LEAN VERIFICATION:
 - Run `lake_build` (lean_dir="proofs") to verify the generated Lean proofs.
 - If it fails: ALWAYS call `return_to_previous_task` to go back to the Aeneas proof stage. Strengthen the theorems/specs/proofs. Use lean-lsp-mcp and the skills for Aeneas to check the proof. Do NOT summarise. Do NOT present options.
 - Do NOT ask "What would you like to do?". The fix IS improving the theorems/specs/proofs, just do it.
 - When lake_build returns exit_code 0, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_LEAN_VERIFICATION_HAX = """\
STAGE {stage_number} — LEAN VERIFICATION:
 - Run `lake_build` (lean_dir="proofs") to verify the generated Lean proofs.
 - If it fails: ALWAYS call `return_to_previous_task` to go back to the hax-annotation stage. Strengthen hax preconditions in src/lib.rs
	(e.g. `#[hax_lib::requires(x < 255)]` for u8 overflow). Then cargo_build,
	cargo_hax_into_lean, lake_build. Do NOT summarise. Do NOT present options.
 - Do NOT ask "What would you like to do?". The fix IS preconditions—do it.
 - NEVER edit generated Lean files under proofs/lean/ (including extraction/*.lean).
 - When lake_build returns exit_code 0, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_CARGO_HAX_INTO_LEAN = """\
STAGE {stage_number} — CARGO HAX INTO LEAN:
 - Run `cargo_hax_into_lean` to translate Rust+hax to Lean.
 - If it fails, use `return_to_previous_task` to return to the hax-annotation stage and adjust the hax annotations.
 - If it succeeds, the pipeline advances automatically. Continue with the new current task.
"""

STAGE_ADD_HAX_ANNOTATIONS = """\
STAGE {stage_number} — ADD HAX ANNOTATIONS:
 - This stage is REQUIRED. You MUST add hax annotations before proceeding.
 - FIRST use the `subagent_add_hax_annotations` tool to delegate to the specialist subagent `hax-annotator`.
	It applies baseline hax contracts and writes `specs/hax_annotations.txt`.
 - Wait for `hax-annotator` to finish before continuing.
 - Then read the current `src/lib.rs`, and strengthen annotations as needed:
	- `#[hax_lib::requires(true)]` can be used when the goal is only to assert panic freedom for all inputs.
	- `#[hax_lib::requires(...)]` can be used when panic freedom or correctness requires explicit assumptions on the function arguments
	- `#[hax_lib::ensures(|result| ...)]` is used to specify the postcondition, so What must hold about the returned value after a successful execution of the function.
    -  #[hax_lib::ensures(|_| true)] is used when you do not want to constrain the result, and only care about properties like panic freedom.
    - You should use at most one `#[hax_lib::requires(...)]` and one
		  `#[hax_lib::ensures(...)]` per function.
		- If multiple preconditions are needed, combine them using `&&`:
		  #[hax_lib::requires(conditon1 && conditon2 && conditon3)]
		- If multiple postconditions are needed, combine them using `&&`:
		  #[hax_lib::ensures(|result| conditon1 && conditon2 && conditon3)]
	-   hax_lib::loop_decreases!(...) must be used to prove termination of while loops (or recursion) when applicable. 
         It takes a usize expression that strictly decreases at each iteration. 
 	     This macro must be placed inside the loop, immediately after loop_invariant or as the first statement if no invariant is present. This must be the vert first statement in the loop body
    - `#[hax_lib::loop_invariant!(|closure|...)]` 
    	is used to specify a loop invariant when applicable. It must be placed as the very first statement in the loop.
		For for loops, the invariant is written as a closure (|i| ...) that takes the loop index and returns a proposition, 
  		and it must not refer to variables introduced within the loop body. This is only supported for specific loop patterns so for i in start..end, stepped ranges.
		For while loops, the invariant is written directly as a proposition (not a closure).
    -  #[hax_lib::lean::proof_method::grind] wil use the grind tatic to resolve the goals in the proof. Use grind for general arithmetic and logical reasoning, and bv_decide for goals involving bit-vector operations.
	- Avoid using Rust associated constants like `u8::MAX` in specifications
	if they are not supported by the backend. Prefer equivalent literals
	(e.g., 255) to avoid extraction errors in Lean
	-  Write the updated file with `write_file`.
	 - Also update annotation descriptions in `specs/hax_annotations.txt`.
	 - Then run `cargo_build` to verify the annotated code still compiles.
	 - Do NOT proceed until cargo_build returns exit_code 0.
	 - If the annotated code fails to compile, This often means the prover found a counter example. strengthen the `requires`
	  clause rather than weakening the `ensures` clause (unless correctness
	  does not depend on the exact result)
 - After writing the annotations, use `advance_to_next_task` to proceed to the next stage.
"""

SEQUENTIAL_STAGE_INSTRUCTIONS = """You are running in sequential mode.
You should start by calling `get_current_task_description` to get the description and instructions for the current task.
Then call `list_task_summaries` to get summaries of completed tasks, which may help inform your work.
Each of the tasks is associated with a single session. Whenever you advance to a new task or the pipeline auto-advances, you must produce a short summary of your work, and then end the session.
The orchestration code will then start a new session with instructions for the next task, and a fresh tool set that includes the global tools and the stage-specific tools for that new task.
If you encounter issues that require you to revisit a previous stage, use the `return_to_previous_task` tool, then end the session.
If the get_current_task_description tool mentions tools that are not available to you, you need to produce a summary and end the session, so the orchestration code can start a new session with the proper tools for the current task.
Whenever you end the session to hand off to another agent, you should call `task_handoff_summary` to save a summary of the current stage to the log.
This log can be accessed using `list_previous_task_summaries` and `get_task_summary` to inform your work."""
