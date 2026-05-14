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
 - Review and improve the generated theorems, specifications, and proofs as needed, including strengthening or simplifying assumptions, refining postconditions, and adding any missing loop invariants, recursive specifications, or termination arguments.
 - Do NOT call or create a subagent to write Aeneas proofs. The main agent owns this proof work.
 - When the MCP server reports that all proof obligations for the selected panic-capable functions are discharged, proceed to the next stage with `advance_to_next_task`.

 - HANDLING AENEAS-GENERATED AXIOMS (external functions like `Vec::pop`, `Vec::push`, FFI, SIMD, etc):
   - Sometimes aeneas cannot translate the rust code, then an axiom is generated in the `funsexternal.lean` files. This is expected and fine; the axiom serves as a placeholder for the external function's semantics that your proof can unfold via `simp only [<def_name>]` to reason about the function's behavior in terms of its inputs and outputs.
   - Aeneas emits an `axiom` for every external/opaque Rust function in `FunsExternal_Template.lean`
     (and similarly in `TypesExternal_Template.lean` for types). The generated `Funs.lean` and
     your panic-freedom proofs reference these names directly.
   - DO NOT delete, rename, or rewrite the axiom in the `_Template.lean` file. Removing it leaves
     dangling references in the generated code and breaks the build.
   - INSTEAD, write a hand-written Lean 4 `def` in `FunsExternal.lean` (or `TypesExternal.lean`)
     with the SAME fully-qualified name, the SAME type signature, and the SAME `@[rust_fun "..."]`
     attribute as the template axiom. Use the def you created in the proof you are trying to prove panic freedom for
     this can be using simp to simplfy the proof obligations to the point where the tactics or unfolding can solve the goal, or it can be by providing the necessary assumptions and proof steps so
     that `agrind`, `scalar_tac`, or `grind` can discharge.
   - The template axiom stays as the public declaration; the `def` you add is what the proof
     actually reasons about. Proving panic freedom is about finding the smallest precondition
     that rules out the panic paths — not about removing or weakening the axiom.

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
   another example on how you write an def for an aximos
    /- FunsExternal_Template.lean -/
    axiom core.mem.swap
    (T : Type) : T → T → State → Result (State × (T × T))
   the lean4 def you write to model the axiom above:
    /- FunsExternal.lean -/
    def core.mem.swap
    (T : Type) : T → T → State → Result (State × (T × T)) :=
    fun x y s => .ok (s, (y, x))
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
    (
        "Read `Cargo.toml`, `src/lib.rs`, and relevant public module files with `read_file`.",
        STAGE_READ_CRATE,
    ),
    (
        "Run `cargo_build` to verify that the full crate compiles.",
        STAGE_CARGO_BUILD_RUST_CODE,
    ),
    (
        "Generate unit and property tests for the crate's public API by delegating with `subagent_generate_rust_tests`, then review/improve them with `write_file`.",
        STAGE_GENERATE_UNIT_TESTS,
    ),
    (
        "Run `cargo_test` to verify that all crate tests pass. If it fails, use `return_to_previous_task` to return to the previous stage and adjust the tests.",
        STAGE_CARGO_TEST,
    ),
    (
        "Load the Aeneas skills (`aeneas-lean-core`, `aeneas-tactics-quickref`, `lean-lsp-mcp`, `proof-patterns`), inspect the entire crate for public functions that can actually panic, then write Lean theorems, specifications, and proofs only for those panic-capable functions",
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
