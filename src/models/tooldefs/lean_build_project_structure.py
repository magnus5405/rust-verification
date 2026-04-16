from __future__ import annotations

from pathlib import Path
# The idea of this function is to create the project structure as in the getting started in Aeneas guide
# I am not sure if we need this, or we have somethin similar, but I think it is good
# Magnus and alexsander, have a look at the getting started guide in Aeneas and see if this is something we want to have, or if we already have it in some form
# I was also not sure where else to put this, so right now it is in tooldefs:))
def create_files(crate_name: str, project_name: str) -> None:
    """Create an Aeneas-style Lean project scaffold."""
    files = {
        "lakefile.lean": f"""import Lake
open Lake DSL

package {project_name} where

lean_lib {crate_name} where
""",
        "lean-toolchain": "leanprover/lean4:stable\n",
        f"{crate_name}.lean": f"""import {crate_name}.Code.Types
import {crate_name}.Code.Funs
import {crate_name}.Code.FunsExternal
import {crate_name}.Code.TypesExternal
import {crate_name}.Spec.Basic
import {crate_name}.Properties.Basic
""",
        f"{crate_name}/Code/Types.lean": f"""namespace {crate_name}.Code

-- Generated types go here

end {crate_name}.Code
""",
        f"{crate_name}/Code/Funs.lean": f"""namespace {crate_name}.Code

-- Generated functions go here

end {crate_name}.Code
""",
        f"{crate_name}/Code/FunsExternal.lean": f"""namespace {crate_name}.Code

-- Fill in external function definitions here

end {crate_name}.Code
""",
        f"{crate_name}/Code/TypesExternal.lean": f"""namespace {crate_name}.Code

-- Fill in external type definitions here

end {crate_name}.Code
""",
        f"{crate_name}/Spec/Basic.lean": f"""namespace {crate_name}.Spec

-- Pure specifications go here

end {crate_name}.Spec
""",
        f"{crate_name}/Properties/Basic.lean": f"""namespace {crate_name}.Properties

-- Proofs go here

end {crate_name}.Properties
""",
    }

    root = Path(project_name)
    root.mkdir(parents=True, exist_ok=True)

    for relative_path, content in files.items():
        full_path = root / relative_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        if full_path.exists():
            continue
        full_path.write_text(content, encoding="utf-8")
