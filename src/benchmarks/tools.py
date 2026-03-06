"""Custom Copilot SDK tools for the benchmark pipeline.

Provides cargo build, cargo test, cargo hax into lean, lake build,
and file read/write tools that the AI can invoke during a benchmark session.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import tomllib
from typing import Any, Dict

from copilot.tools import define_tool
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Pydantic parameter models
# ---------------------------------------------------------------------------

class CargoBuildParams(BaseModel):
    """Parameters for cargo build tool — no user input needed."""
    pass


class CargoTestParams(BaseModel):
    """Parameters for cargo test tool — no user input needed."""
    pass


class CargoHaxIntoLeanParams(BaseModel):
    """Parameters for cargo hax into lean tool — no user input needed."""
    pass


class LakeBuildParams(BaseModel):
    """Parameters for lake build tool."""
    lean_dir: str = Field(
        default="proofs",
        description="Sub-directory (relative to workspace) containing the Lake project",
    )


class WriteFileParams(BaseModel):
    """Parameters for writing a file inside the workspace."""
    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")
    content: str = Field(description="Full file content to write")


class ReadFileParams(BaseModel):
    """Parameters for reading a file inside the workspace."""
    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")


class ListFilesParams(BaseModel):
    """Parameters for listing files in the workspace."""
    path: str = Field(
        default=".",
        description="Relative directory path within the workspace to list",
    )


# ---------------------------------------------------------------------------
# Subprocess helper
# ---------------------------------------------------------------------------

async def _run_cmd(
    *args: str,
    cwd: Path | None = None,
    timeout: int = 300,
) -> Dict[str, Any]:
    """Run a subprocess and capture output."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
        )
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
        return {
            "exit_code": proc.returncode,
            "stdout": stdout_bytes.decode("utf-8", errors="replace"),
            "stderr": stderr_bytes.decode("utf-8", errors="replace"),
        }
    except asyncio.TimeoutError:
        proc.kill()  # type: ignore[union-attr]
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Command timed out after {timeout}s",
        }
    except FileNotFoundError as exc:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Command not found: {exc}",
        }


# ---------------------------------------------------------------------------
# Path-safety helper
# ---------------------------------------------------------------------------

def _safe_resolve(workspace: Path, relative: str) -> Path:
    """Resolve *relative* inside *workspace*, raising on traversal."""
    resolved = (workspace / relative).resolve()
    ws_resolved = workspace.resolve()
    if not str(resolved).startswith(str(ws_resolved)):
        raise ValueError(f"Path escapes workspace: {relative}")
    return resolved


def _lean_package_name(workspace: Path) -> str:
    """Return a Lake-safe package name derived from Cargo.toml or the workspace name."""
    cargo_toml = workspace / "Cargo.toml"
    raw_name = workspace.name

    if cargo_toml.exists():
        try:
            cargo_data = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
            raw_name = str(cargo_data.get("package", {}).get("name", raw_name))
        except (OSError, tomllib.TOMLDecodeError, TypeError, ValueError):
            raw_name = workspace.name

    return raw_name.replace("-", "_").replace(" ", "_")


def _default_lake_dir(workspace: Path, requested_dir: str) -> Path:
    """Prefer the Hax Lean output directory when the default proofs path is requested."""
    if requested_dir == "proofs":
        hax_dir = workspace / "proofs" / "lean"
        if hax_dir.is_dir():
            return hax_dir
    return _safe_resolve(workspace, requested_dir)


def _ensure_hax_lakefile(workspace: Path, lean_dir: Path) -> bool:
    """Create lakefile.toml for Hax-generated Lean output when missing."""
    if not (lean_dir / "extraction").is_dir():
        return False

    lakefile_toml = lean_dir / "lakefile.toml"
    lakefile_lean = lean_dir / "lakefile.lean"
    if lakefile_toml.exists() or lakefile_lean.exists():
        return False

    package_name = _lean_package_name(workspace)
    lakefile_toml.write_text(
        (
            f'name = "{package_name}"\n'
            'version = "0.1.0"\n'
            f'defaultTargets = ["{package_name}"]\n\n'
            '[[lean_lib]]\n'
            f'name = "{package_name}"\n\n'
            '[[require]]\n'
            'name = "Hax"\n'
            'git.url = "https://github.com/cryspen/hax"\n'
            'git.subDir = "hax-lib/proof-libs/lean"\n'
            'rev = "main"\n'
        ),
        encoding="utf-8",
    )
    return True


# ---------------------------------------------------------------------------
# Tool factory
# ---------------------------------------------------------------------------

def create_benchmark_tools(workspace: Path) -> list:
    """Return a list of Copilot SDK tools bound to *workspace*.

    The returned list can be passed straight into
    ``client.create_session({"tools": tools, ...})``.
    """
    ws = workspace.resolve()

    # -- cargo build --------------------------------------------------------
    @define_tool(
        name="cargo_build",
        description=(
            "Run `cargo build` on the Rust project in the benchmark workspace. "
            "Returns exit_code, stdout, and stderr. Use this to check whether "
            "the code compiles. If exit_code != 0 read stderr for error details."
        ),
    )
    async def cargo_build(params: CargoBuildParams) -> dict:
        return await _run_cmd(
            "cargo", "build",
            "--manifest-path", str(ws / "Cargo.toml"),
        )

    # -- cargo test ---------------------------------------------------------
    @define_tool(
        name="cargo_test",
        description=(
            "Run `cargo test` on the Rust project in the benchmark workspace. "
            "Returns exit_code, stdout, and stderr. If tests fail, read stdout "
            "for assertion details and fix the code or tests accordingly."
        ),
    )
    async def cargo_test(params: CargoTestParams) -> dict:
        return await _run_cmd(
            "cargo", "test",
            "--manifest-path", str(ws / "Cargo.toml"),
        )

    # -- cargo hax into lean ------------------------------------------------
    @define_tool(
        name="cargo_hax_into_lean",
        description=(
            "Run `cargo hax into lean` to translate Rust code (with hax macros) "
            "into Lean 4 proof files. Output lands in the proofs/ directory. "
            "Returns exit_code, stdout, and stderr."
        ),
    )
    async def cargo_hax_into_lean(params: CargoHaxIntoLeanParams) -> dict:
        result = await _run_cmd(
            "cargo", "hax", "into", "lean",
            cwd=ws,
            timeout=120,
        )
        if result["exit_code"] == 0:
            lean_dir = _default_lake_dir(ws, "proofs")
            result["generated_lakefile"] = _ensure_hax_lakefile(ws, lean_dir)
            result["lean_project_dir"] = str(lean_dir.relative_to(ws))
        return result

    # -- lake build ---------------------------------------------------------
    @define_tool(
        name="lake_build",
        description=(
            "Run `lake build` in the Lean project directory to verify proofs. "
            "Returns exit_code, stdout, and stderr. If exit_code != 0 read "
            "stderr for Lean type-checking or proof errors."
        ),
    )
    async def lake_build(params: LakeBuildParams) -> dict:
        lean_dir = _default_lake_dir(ws, params.lean_dir)
        _ensure_hax_lakefile(ws, lean_dir)
        return await _run_cmd("lake", "build", cwd=lean_dir, timeout=300)

    # -- write file ---------------------------------------------------------
    @define_tool(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_main.rs', etc."
        ),
    )
    async def write_file(params: WriteFileParams) -> dict:
        target = _safe_resolve(ws, params.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(params.content, encoding="utf-8")
        return {"status": "ok", "path": str(target.relative_to(ws))}

    # -- read file ----------------------------------------------------------
    @define_tool(
        name="read_file",
        description=(
            "Read the contents of a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs'. Returns the full file text."
        ),
    )
    async def read_file(params: ReadFileParams) -> dict:
        target = _safe_resolve(ws, params.path)
        if not target.exists():
            return {"error": f"File not found: {params.path}"}
        content = target.read_text(encoding="utf-8", errors="replace")
        return {"content": content, "path": params.path}

    # -- list files ---------------------------------------------------------
    @define_tool(
        name="list_files",
        description=(
            "List files and directories in the benchmark workspace. "
            "Use relative paths like '.' or 'src'. "
            "Returns a list of names (directories end with /)."
        ),
    )
    async def list_files(params: ListFilesParams) -> dict:
        target = _safe_resolve(ws, params.path)
        if not target.is_dir():
            return {"error": f"Not a directory: {params.path}"}
        entries = []
        for child in sorted(target.iterdir()):
            name = child.name + ("/" if child.is_dir() else "")
            entries.append(name)
        return {"path": params.path, "entries": entries}

    return [
        cargo_build,
        cargo_test,
        cargo_hax_into_lean,
        lake_build,
        write_file,
        read_file,
        list_files,
    ]
