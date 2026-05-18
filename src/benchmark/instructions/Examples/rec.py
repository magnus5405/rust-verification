"""Aeneas recursive loop proof snippet example."""

AENEAS_PROOF_RECURSIVE = """\
@[step]
theorem my_countdown_spec
  (n : Std.I32)
  (h : n.val ≥ 0) :
  recursion.resursive_functions.my_countdown n ⦃ c => c.val = 0 ⦄ := by
  unfold recursion.resursive_functions.my_countdown
  split
  agrind
  step*
  termination_by Int.toNat n.val
  decreasing_by scalar_decr_tac
"""

IDEA_OF_AENEAS_PROOF_RECURSIVE = """\
Proving recursive-function theorems in Aeneas usually follows this patteren:

1. Start from the function shape
Inspect the recursive call and identify what input changes at each step. This tells you where termination evidence must come from.

2. State the key safety/well-formedness precondition
You often need a precondition that keeps recursion in a valid domain.

3. Choose a termination measure
Pick a natural-number measure that strictly decreases on each recursive call.
A good heuristic is to find the argument that is reduced by the recursive call;
This can be hard to finde, so makre sure you inspect the function body of the generated leanmonad and rust code carefully.


4. Encode termination explicitly
Use:
  termination_by <measure>
  decreasing_by scalar_decr_tac
to prove that each recursive step makes progress.
This is usually dont at last step, when you have resolved all of the goals.
If you are in doubt on how to show termination, look at the Aeneas skill proof patterens and quickref for common tactics and strategies.

5. Prove the body by unfold + case split + step
A common proof skeleton is:
- `unfold <function>`
- split the base/recursive branches (`split` or `by_cases`)
- solve the base branch directly
- use `step*` on the recursive branch and discharge remaining goals (bounds/arithmetic)
- look in proof patterens for details

6. Connect to the postcondition
After branch proofs and termination are established, conclude the target postcondition (here, `c.val = 0`).

In short: precondition for domain safety, explicit decreasing measure for termination, then unfold/split/step to complete correctness.
"""

__all__ = ["AENEAS_PROOF_RECURSIVE", "IDEA_OF_AENEAS_PROOF_RECURSIVE"]
