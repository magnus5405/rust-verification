
-- Experimental lean backend for Hax
-- The Hax prelude library can be found in hax/proof-libs/lean
import Hax
import Std.Tactic.Do
import Std.Do.Triple
import Std.Tactic.Do.Syntax
open Std.Do
open Std.Tactic

set_option mvcgen.warning false
set_option linter.unusedVariables false


namespace run_1

def swap (N : usize) (arr : (RustArray u8 N)) (i : usize) (j : usize) :
    RustM (RustArray u8 N) := do
  let t : u8 ← arr[i]_?;
  let arr : (RustArray u8 N) ←
    (rust_primitives.hax.monomorphized_update_at.update_at_usize
      arr
      i
      (← arr[j]_?));
  let arr : (RustArray u8 N) ←
    (rust_primitives.hax.monomorphized_update_at.update_at_usize arr j t);
  (pure arr)

set_option hax_mvcgen.specset "bv" in
@[hax_spec]
def swap.spec (N : usize) (arr : (RustArray u8 N)) (i : usize) (j : usize) :
    Spec
      (requires := do ((0 : i32) ==? (1 : i32)))
      (ensures := fun _ => do (pure true))
      (swap (N : usize) (arr : (RustArray u8 N)) (i : usize) (j : usize)) := {
  pureRequires := by hax_construct_pure <;> bv_decide
  pureEnsures := by hax_construct_pure <;> bv_decide
  contract := by hax_mvcgen [swap] <;> bv_decide
}

end run_1

