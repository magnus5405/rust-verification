from src.benchmark.instructions.task_descriptions.common import (
    STAGE_AENEAS_INIT,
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
 - Before writing any theorem, inspect the entire crate: `Cargo.toml`, `src/lib.rs`, public module files, and callees reached from public functions.
 - Identify the public functions that can actually panic through their own bodies or callees, including indexing, unwrap/expect, arithmetic overflow, explicit panic/assert, remove on an invalid index, division by zero, or other partial operations.
 - Write Aeneas specification theorems, with relevant preconditions and postconditions, only for the panic-capable public functions.
  - Avoid `True` postconditions for functional-correctness theorems.

    A postcondition of `True` is allowed only when the theorem is explicitly a
    panic-freedom, no-failure, reachability, or translation/symbolic-execution theorem.

    When using a `True` postcondition, the theorem must have:
    - a meaningful precondition that rules out panic/failure cases, when such cases exist;
    - a theorem name or comment that clearly says the theorem proves panic-freedom or safety;
    - no claim that the theorem proves functional correctness.
 - Do NOT write Aeneas panic-freedom theorems for functions that cannot panic, even if Aeneas generated monadic-looking Lean code for them.
 - Use lean-lsp-mcp to check the status of the proof goals as you work on the proofs.
 - CRITICAL: All file_path parameters passed to lean-lsp-mcp tools must be relative to the Lean project root
   (the proofs/ directory containing lakefile.lean), NOT the workspace root.
   Use run_1/Code/Funs.lean, not proofs/run_1/Code/Funs.lean.
 - Review and improve the generated theorems, specifications, and proofs as needed, including strengthening or simplifying assumptions, refining postconditions, and adding any missing loop invariants, recursive specifications, or termination arguments.
 - Do NOT call or create a subagent to write Aeneas proofs. The main agent owns this proof work.
 - When the MCP server reports that all proof obligations for the selected panic-capable functions are discharged, proceed to the next stage with `advance_to_next_task`.

 - HANDLING AENEAS-GENERATED AXIOMS (external functions like `Vec::pop`, `Vec::push`, FFI, SIMD, etc):
   - Sometimes Aeneas cannot translate a Rust function and emits an axiom in the external Lean files.
     This is expected. The axiom is a placeholder declaration for an opaque function.
   - Aeneas emits an `axiom` for every external/opaque Rust function in `FunsExternal_Template.lean`
     (and similarly in `TypesExternal_Template.lean` for types). The generated `Funs.lean` and
     your panic-freedom proofs reference these names directly.
   - DO NOT delete, rename, or rewrite the axiom in the `_Template.lean` file. Removing it leaves
     dangling references in the generated code and breaks the build.
   - INSTEAD, write a hand-written Lean 4 `def` in `FunsExternal.lean` (or `TypesExternal.lean`)
     that models the external function closely enough for the panic-freedom proof you are doing.
     The model should use the SAME fully-qualified name, the SAME type signature, and the SAME
     `@[rust_fun "..."]` attribute as the template axiom.
   - Use the hand-written `def` in the proof by unfolding or simplifying it, for example
     `simp only [<qualified.name>]` or `unfold <qualified.name>`. The point is to expose concrete
     behavior so the remaining proof obligations can be solved by assumptions and tactics such as
     `agrind`, `scalar_tac`, or `grind`.
   - The template axiom stays in place. Proving panic freedom is about adding the concrete Lean
     definitions needed by the current proof and finding the smallest precondition that rules out
     panic paths, not about removing or weakening generated axioms.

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

CARGO_CRATE_AENEAS_TASKS: list[tuple[str, str]] = [
    # --- TEMPORARILY SKIPPED FOR TESTING (pipeline stages commented out) ---
    #(
    #    "Read `Cargo.toml`, `src/lib.rs`, and relevant public module files with `read_file`.",
    #    STAGE_READ_CRATE,
    #),
    #(
    #    "Run `cargo_build` to verify that the full crate compiles.",
    #    STAGE_CARGO_BUILD_RUST_CODE,
    #),
    #(
    #    "Generate unit and property tests for the crate's public API by delegating with `subagent_generate_rust_tests`, then review/improve them with `write_file`.",
    #    STAGE_GENERATE_UNIT_TESTS,
    #),
    #(
    #    "Run `cargo_test` to verify that all crate tests pass. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the tests.",
    #    STAGE_CARGO_TEST,
    #),
    # --- END SKIPPED STAGES ---
    (
        "Run `aeneas_init_subagent` to scan the crate for panic-free functions, generate charon exclusions, run charon with --exclude, and run aeneas to produce Lean proof skeletons.",
        STAGE_AENEAS_INIT,
    ),
    (
        "Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), inspect the entire crate for public functions that can actually panic, then write Lean theorems, specifications, and proofs only for those panic-capable functions. When all proofs are complete, run `lean_evaluation` to validate proof quality.",
        STAGE_ADD_AENEAS_PANIC_PROOFS,
    ),
    (
        'After the MCP server reports that the proofs are complete, run `lake_build` (lean_dir="proofs") to verify the Lean proofs one final time. If it fails, use `return_to_previous_task` to return to the Aeneas proof stage, review and improve the theorems, specifications, and proofs, and then retry the verification.',
        STAGE_LEAN_VERIFICATION_AENEAS,
    ),
    (
        "Summarise the results of the entire crate verification process, including any remaining proof obligations or limitations. Then end the session.",
        "",
    ),
]
