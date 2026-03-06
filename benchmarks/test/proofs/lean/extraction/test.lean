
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


namespace test

@[spec]
def over (a : u8) : RustM Bool := do (a <? (16 : u8))

@[spec]
def under (a : u8) : RustM Bool := do (a >? (16 : u8))

@[spec]
def over_and_over_b (a : u8) : RustM Bool := do
  ((← (under a)) &&? (← ((← (over a)) ==? false)))

end test

