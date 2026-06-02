import Aeneas
import Aeneas.Std
import run_1.Code.Funs
import run_1.Code.Types

open Aeneas Aeneas.Std Result
open run_1

#setup_aeneas_simps

/- **Spec theorem for `run_1::swap`**
  Swaps the elements at indices `i` and `j` in the array.
  The result at `i` equals the original at `j`, the result at `j` equals the
  original at `i`, and all other positions are unchanged. -/
@[step]
theorem swap.spec {N : Usize} (arr : Array U8 N) (i j : Usize)
    (hi : i.val < N.val) (hj : j.val < N.val) :
    swap arr i j
    ⦃ (arr' : Array U8 N) =>
      arr'[i.val]!.val = arr[j.val]!.val ∧
      arr'[j.val]!.val = arr[i.val]!.val ∧
      ∀ (k : Nat), k < N.val → k ≠ i.val → k ≠ j.val → arr'[k]!.val = arr[k]!.val
    ⦄ := by
  unfold swap
  step*
  · -- All bounds preconditions handled by step*
    -- (step* auto-discharged the bounds checks using hi and hj)
    -- Single remaining goal: the postcondition
    split_conjs
    · -- Conjunct 1: arr'[i]!.val = arr[j]!.val
      grind
    · -- Conjunct 2: arr'[j]!.val = arr[i]!.val
      grind
    · -- Conjunct 3: ∀ k, k < N.val, k ≠ i.val, k ≠ j.val → arr'[k]!.val = arr[k]!.val
      intro k hk hki hkj
      grind
