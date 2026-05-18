import Aeneas
import test158.Code.Funs
import test158.Code.Types

open Aeneas Aeneas.Std

open test158

#setup_aeneas_simps

/-- **Spec theorem for `test158::double`**
  Multiplies the input by 2. Requires `x.val ≤ 127` to avoid overflow. -/
@[step]
theorem double.spec (x : U8) (h : x.val ≤ 127) :
    double x ⦃ (result : U8) => result.val = 2 * x.val ⦄ := by
  unfold double
  step*
