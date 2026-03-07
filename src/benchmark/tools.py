"""Custom Copilot SDK tools for the benchmark pipeline.

Provides cargo build, cargo test, cargo hax into lean, lake build,
and file read/write tools that the AI can invoke during a benchmark session.

Tools enforce a strict sequential pipeline:
  cargo_build → cargo_test → cargo_hax_into_lean → lake_build

Each stage must complete with exit_code 0 before the next stage can run.
On success (exit_code 0) only stdout is returned; on failure both stdout
and full stderr are included so the AI can diagnose and fix the issue.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
import tomllib
from typing import Any, Callable, Dict, List

from copilot.tools import define_tool
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Pipeline state tracker
# ---------------------------------------------------------------------------


@dataclass
class PipelineStageRecord:
    """A single recorded stage execution."""

    stage: str
    exit_code: int
    stdout: str
    stderr: str


@dataclass
class PipelineState:
    """Tracks which pipeline stages have completed successfully.

    Enforces the sequential ordering:
      cargo_build → cargo_test → cargo_hax_into_lean → lake_build

    Writing to source files resets dependent stages so the AI must
    rebuild / retest before proceeding.
    """

    build_passed: bool = False
    tests_passed: bool = False
    hax_passed: bool = False
    lake_passed: bool = False
    log: List[PipelineStageRecord] = field(default_factory=list)

    def on_src_written(self) -> None:
        """Source code changed — rebuild required before anything else."""
        self.build_passed = False
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def on_tests_written(self) -> None:
        """Test files changed — retest required."""
        self.tests_passed = False

    def record(self, stage: str, exit_code: int, stdout: str, stderr: str) -> None:
        self.log.append(PipelineStageRecord(
            stage=stage, exit_code=exit_code, stdout=stdout, stderr=stderr,
        ))

    def summary(self) -> Dict[str, Any]:
        """Return a JSON-safe summary of stage pass/fail status."""
        return {
            "build_passed": self.build_passed,
            "tests_passed": self.tests_passed,
            "hax_passed": self.hax_passed,
            "lake_passed": self.lake_passed,
            "stages": [
                {"stage": r.stage, "exit_code": r.exit_code}
                for r in self.log
            ],
        }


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
    timeout: int = 600,
    on_output: Callable[[str], None] | None = None,
) -> Dict[str, Any]:
    """Run a subprocess and capture output.

    When *on_output* is provided, stdout and stderr lines are streamed to
    the callback as they arrive (for live TUI display).
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
        )
    except FileNotFoundError as exc:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Command not found: {exc}",
        }

    if on_output is None:
        # Original non-streaming path
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {timeout}s",
            }
        return {
            "exit_code": proc.returncode,
            "stdout": stdout_bytes.decode("utf-8", errors="replace"),
            "stderr": stderr_bytes.decode("utf-8", errors="replace"),
        }

    # Streaming path: read lines and call on_output for each
    stdout_parts: list[str] = []
    stderr_parts: list[str] = []

    async def _read_stream(
        stream: asyncio.StreamReader, acc: list[str],
    ) -> None:
        while True:
            line = await stream.readline()
            if not line:
                break
            decoded = line.decode("utf-8", errors="replace")
            acc.append(decoded)
            try:
                on_output(decoded.rstrip("\n\r"))
            except Exception:
                pass  # Never let callback errors kill the reader

    try:
        await asyncio.wait_for(
            asyncio.gather(
                _read_stream(proc.stdout, stdout_parts),  # type: ignore[arg-type]
                _read_stream(proc.stderr, stderr_parts),  # type: ignore[arg-type]
            ),
            timeout=timeout,
        )
        await proc.wait()
    except asyncio.TimeoutError:
        proc.kill()
        return {
            "exit_code": -1,
            "stdout": "".join(stdout_parts),
            "stderr": f"Command timed out after {timeout}s",
        }

    return {
        "exit_code": proc.returncode,
        "stdout": "".join(stdout_parts),
        "stderr": "".join(stderr_parts),
    }


def _format_result(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Format tool result based on exit code.

    exit_code 0  → return stdout only (drop stderr).
    exit_code != 0 → return both stdout and full stderr.
    """
    if raw["exit_code"] == 0:
        return {"exit_code": 0, "stdout": raw.get("stdout", "")}
    return raw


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

def create_benchmark_tools(
    workspace: Path,
    on_output: Callable[[str], None] | None = None,
) -> tuple[list, PipelineState]:
    """Return a list of Copilot SDK tools bound to *workspace* and the pipeline state.

    Tools enforce a strict sequential pipeline. Each stage must succeed
    (exit_code 0) before the next stage can be invoked.

    When *on_output* is provided, command tools stream stdout/stderr lines
    to the callback for live TUI display.

    Returns ``(tools, pipeline_state)`` so callers can inspect stage
    results and logs after the session completes.
    """
    ws = workspace.resolve()
    state = PipelineState()

    # -- cargo build --------------------------------------------------------
    @define_tool(
        name="cargo_build",
        description=(
            "Run `cargo build` on the Rust project in the benchmark workspace. "
            "Returns exit_code and stdout on success. On failure returns "
            "exit_code, stdout, and stderr. "
            "PREREQUISITE: src/lib.rs must exist and contain code. "
            "This must succeed (exit_code 0) before cargo_test can be run."
        ),
    )
    async def cargo_build(params: CargoBuildParams) -> dict:
        lib_rs = ws / "src" / "lib.rs"
        if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: src/lib.rs is missing or empty. "
                    "Write source code to src/lib.rs with write_file first."
                ),
            }
        raw = await _run_cmd(
            "cargo", "build",
            "--manifest-path", str(ws / "Cargo.toml"),
            on_output=on_output,
        )
        state.record("cargo_build", raw["exit_code"], raw["stdout"], raw["stderr"])
        if raw["exit_code"] == 0:
            state.build_passed = True
        return _format_result(raw)

    # -- cargo test ---------------------------------------------------------
    @define_tool(
        name="cargo_test",
        description=(
            "Run `cargo test` on the Rust project in the benchmark workspace. "
            "PREREQUISITE: cargo_build must have succeeded (exit_code 0) first. "
            "Returns exit_code and stdout on success. On failure returns "
            "exit_code, stdout, and stderr."
        ),
    )
    async def cargo_test(params: CargoTestParams) -> dict:
        if not state.build_passed:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: cargo_build must succeed (exit_code 0) before "
                    "running cargo_test. Run cargo_build first."
                ),
            }
        # Check that at least one test file with #[test] exists
        tests_dir = ws / "tests"
        has_tests = False
        if tests_dir.is_dir():
            for tf in tests_dir.rglob("*.rs"):
                content = tf.read_text(encoding="utf-8", errors="replace")
                if "#[test]" in content:
                    has_tests = True
                    break
        # Also check for inline tests in src/lib.rs
        if not has_tests:
            lib_rs = ws / "src" / "lib.rs"
            if lib_rs.exists():
                src = lib_rs.read_text(encoding="utf-8", errors="replace")
                if "#[test]" in src:
                    has_tests = True
        if not has_tests:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: No tests found. Write at least one test file "
                    "containing #[test] functions to tests/test_main.rs "
                    "using write_file before running cargo_test."
                ),
            }
        raw = await _run_cmd(
            "cargo", "test",
            "--manifest-path", str(ws / "Cargo.toml"),
            on_output=on_output,
        )
        state.record("cargo_test", raw["exit_code"], raw["stdout"], raw["stderr"])
        if raw["exit_code"] == 0:
            state.tests_passed = True
        return _format_result(raw)

    # -- cargo hax into lean ------------------------------------------------
    @define_tool(
        name="cargo_hax_into_lean",
        description=(
            "Run `cargo hax into lean` to translate Rust code (with hax macros) "
            "into Lean 4 proof files. Output lands in the proofs/ directory. "
            "PREREQUISITES: cargo_build AND cargo_test must both have succeeded "
            "(exit_code 0) first. You should add hax annotations and rebuild "
            "before calling this."
        ),
    )
    async def cargo_hax_into_lean(params: CargoHaxIntoLeanParams) -> dict:
        if not state.build_passed:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: cargo_build must succeed (exit_code 0) before "
                    "running cargo_hax_into_lean. Run cargo_build first."
                ),
            }
        if not state.tests_passed:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: cargo_test must succeed (exit_code 0) before "
                    "running cargo_hax_into_lean. Write tests and run "
                    "cargo_test first."
                ),
            }
        # Check that hax annotations are present in src/lib.rs
        lib_rs = ws / "src" / "lib.rs"
        if lib_rs.exists():
            src = lib_rs.read_text(encoding="utf-8", errors="replace")
            if "hax_lib::" not in src:
                return {
                    "exit_code": -1,
                    "error": (
                        "BLOCKED: src/lib.rs does not contain hax annotations. "
                        "Add hax macro annotations (e.g. #[hax_lib::requires(...)], "
                        "#[hax_lib::ensures(...)]) to your Rust code, rebuild "
                        "with cargo_build, then run this tool."
                    ),
                }
        raw = await _run_cmd(
            "cargo", "hax", "into", "lean",
            cwd=ws,
            timeout=120,
            on_output=on_output,
        )
        state.record(
            "cargo_hax_into_lean", raw["exit_code"], raw["stdout"], raw["stderr"],
        )
        result = _format_result(raw)
        if raw["exit_code"] == 0:
            state.hax_passed = True
            lean_dir = _default_lake_dir(ws, "proofs")
            result["generated_lakefile"] = _ensure_hax_lakefile(ws, lean_dir)
            result["lean_project_dir"] = str(lean_dir.relative_to(ws))
        return result

    # -- lake build ---------------------------------------------------------
    @define_tool(
        name="lake_build",
        description=(
            "Run `lake build` in the Lean project directory to verify proofs. "
            "PREREQUISITE: cargo_hax_into_lean must have succeeded (exit_code 0) "
            "first. On failure returns exit_code, stdout, and stderr with Lean "
            "type-checking or proof errors."
        ),
    )
    async def lake_build(params: LakeBuildParams) -> dict:
        if not state.hax_passed:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: cargo_hax_into_lean must succeed (exit_code 0) "
                    "before running lake_build."
                ),
            }
        lean_dir = _default_lake_dir(ws, params.lean_dir)
        _ensure_hax_lakefile(ws, lean_dir)
        raw = await _run_cmd("lake", "build", cwd=lean_dir, timeout=600, on_output=on_output)
        state.record("lake_build", raw["exit_code"], raw["stdout"], raw["stderr"])
        if raw["exit_code"] == 0:
            state.lake_passed = True
        return _format_result(raw)

    # -- write file ---------------------------------------------------------
    @define_tool(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_main.rs', etc. "
            "Writing to src/ resets the build — you must re-run cargo_build. "
            "Writing to tests/ resets test status — you must re-run cargo_test."
        ),
    )
    async def write_file(params: WriteFileParams) -> dict:
        target = _safe_resolve(ws, params.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(params.content, encoding="utf-8")
        # Reset dependent pipeline stages
        if params.path.startswith("src/"):
            state.on_src_written()
        elif params.path.startswith("tests/"):
            state.on_tests_written()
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

    return (
        [
            cargo_build,
            cargo_test,
            cargo_hax_into_lean,
            lake_build,
            write_file,
            read_file,
            list_files,
        ],
        state,
    )
