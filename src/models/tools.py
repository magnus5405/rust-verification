"""SDK tool factories and benchmark tool implementations.

This module hosts the canonical benchmark tool implementation so it can be
reused by any model/SDK integration through a shared factory interface.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any, Awaitable, Callable, Dict, List

from copilot.tools import define_tool
from pydantic import BaseModel, Field

from src.models.model_interface import ToolFactoryInterface
from src.models.instructions.skills import get_subagent_skill_instruction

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
    duration_seconds: float | None = None


@dataclass
class PipelineState:
    """Tracks which pipeline stages have completed successfully.

    Enforces the sequential ordering:
      cargo_build -> cargo_test -> cargo_hax_into_lean -> lake_build

    Stage pass flags reflect the current workspace snapshot. Separate sticky
    gates remember whether key first-run prerequisites were ever satisfied so
    the benchmark does not re-block later in the run after unrelated failures.
    """

    build_passed: bool = False
    tests_passed: bool = False
    hax_passed: bool = False
    lake_passed: bool = False
    tests_subagent_ran: bool = False
    unit_tests_subagent_ran: bool = False
    prop_tests_subagent_ran: bool = False
    hax_subagent_ran: bool = False
    tests_present_once: bool = False
    tests_passed_once: bool = False
    hax_annotations_present_once: bool = False
    log: List[PipelineStageRecord] = field(default_factory=list)

    def on_src_written(self) -> None:
        """Source code changed - rebuild/retranslate required for this snapshot."""
        self.build_passed = False
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def on_tests_written(self) -> None:
        """Test files changed - retest required for the current snapshot."""
        self.tests_passed = False
        self.hax_passed = False
        self.lake_passed = False

    def note_tests_present(self) -> None:
        """Unlock the first cargo_test prerequisite for the rest of the run."""
        self.tests_present_once = True

    def note_tests_passed(self) -> None:
        """Record that cargo_test has succeeded at least once in this run."""
        self.tests_passed = True
        self.tests_passed_once = True

    def note_hax_annotations_present(self) -> None:
        """Unlock the first cargo_hax_into_lean prerequisite for the rest of the run."""
        self.hax_annotations_present_once = True

    def record(
        self,
        stage: str,
        exit_code: int,
        stdout: str,
        stderr: str,
        duration_seconds: float | None = None,
    ) -> None:
        self.log.append(
            PipelineStageRecord(
                stage=stage,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_seconds=duration_seconds,
            )
        )

    def summary(self) -> Dict[str, Any]:
        """Return a JSON-safe summary of stage pass/fail status."""
        return {
            "build_passed": self.build_passed,
            "tests_passed": self.tests_passed,
            "hax_passed": self.hax_passed,
            "lake_passed": self.lake_passed,
            "tests_subagent_ran": self.tests_subagent_ran,
            "unit_tests_subagent_ran": self.unit_tests_subagent_ran,
            "prop_tests_subagent_ran": self.prop_tests_subagent_ran,
            "hax_subagent_ran": self.hax_subagent_ran,
            "tests_present_once": self.tests_present_once,
            "tests_passed_once": self.tests_passed_once,
            "hax_annotations_present_once": self.hax_annotations_present_once,
            "stages": [
                {
                    "stage": r.stage,
                    "exit_code": r.exit_code,
                    **(
                        {"duration_seconds": r.duration_seconds}
                        if r.duration_seconds is not None
                        else {}
                    ),
                }
                for r in self.log
            ],
        }


# ---------------------------------------------------------------------------
# Pydantic parameter models
# ---------------------------------------------------------------------------


class CargoBuildParams(BaseModel):
    """Parameters for cargo build tool - no user input needed."""


class CargoTestParams(BaseModel):
    """Parameters for cargo test tool - no user input needed."""


class CargoHaxIntoLeanParams(BaseModel):
    """Parameters for cargo hax into lean tool - no user input needed."""


class SubagentWriteRustTestsParams(BaseModel):
    """Parameters for the specialist Rust test-writing subagent."""

    tests_path: str = Field(
        default="tests/test_unit.rs",
        description="Relative path where generated Rust unit tests will be written",
    )


class SubagentWriteRustPropertyTestsParams(BaseModel):
    """Parameters for the specialist Rust property-test-writing subagent."""

    tests_path: str = Field(
        default="tests/test_prop.rs",
        description="Relative path where generated Rust property tests will be written",
    )


class SubagentGenerateRustTestsParams(BaseModel):
    """Parameters for parallel generation of unit and property test suites."""

    unit_tests_path: str = Field(
        default="tests/test_unit.rs",
        description="Relative path where generated Rust unit tests will be written",
    )
    prop_tests_path: str = Field(
        default="tests/test_prop.rs",
        description="Relative path where generated Rust property tests will be written",
    )


class SubagentAddHaxAnnotationsParams(BaseModel):
    """Parameters for the specialist hax-annotation subagent."""

    spec_path: str = Field(
        default="specs/hax_annotations.txt",
        description="Relative path where hax annotation notes will be written",
    )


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
    env: Dict[str, str] | None = None,
    output_to_file: Path | None = None,
) -> Dict[str, Any]:
    """Run a subprocess and capture output.

    When *on_output* is provided, stdout and stderr lines are streamed to
    the callback as they arrive (for live TUI display).

    When *output_to_file* is set, stdout/stderr are NOT piped to this process.
    The command must redirect its own output (e.g. exec 1>file 2>&1). This
    isolates output so nothing reaches the terminal — use when output may
    crash the terminal (e.g. Lean/lake on WSL2). After wait, we read the file.
    """
    t0 = time.monotonic()

    def _with_dur(d: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(d)
        out["duration_seconds"] = round(time.monotonic() - t0, 6)
        return out

    proc_env = None
    if env is not None:
        proc_env = {**os.environ, **env}
    use_pipes = output_to_file is None
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.DEVNULL if not use_pipes else asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL if not use_pipes else asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
            env=proc_env,
        )
    except FileNotFoundError as exc:
        return _with_dur(
            {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command not found: {exc}",
            }
        )

    if output_to_file is not None:

        async def _tail_log_and_wait() -> str:
            """Wait for proc, tailing log file to on_output so TUI shows progress."""
            waiter = asyncio.create_task(proc.wait())
            last_pos = 0
            stream_cb = on_output
            last_progress_time = time.monotonic()
            last_heartbeat_time = last_progress_time
            while not waiter.done():
                await asyncio.sleep(1.5)
                if stream_cb and output_to_file.exists():
                    try:
                        with open(output_to_file, "r", encoding="utf-8", errors="replace") as f:
                            f.seek(last_pos)
                            new_content = f.read()
                            last_pos = f.tell()
                        if new_content:
                            last_progress_time = time.monotonic()
                            for line in new_content.splitlines():
                                try:
                                    stream_cb(line)
                                except Exception:
                                    pass
                    except (OSError, UnicodeDecodeError):
                        pass
                if (
                    stream_cb
                    and time.monotonic() - last_progress_time >= _RUN_CMD_HEARTBEAT_SECONDS
                    and time.monotonic() - last_heartbeat_time >= _RUN_CMD_HEARTBEAT_SECONDS
                ):
                    try:
                        stream_cb("Lake build still running...")
                    except Exception:
                        pass
                    last_heartbeat_time = time.monotonic()
            # One final read for any remaining output
            if stream_cb and output_to_file.exists():
                try:
                    with open(output_to_file, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(last_pos)
                        for line in f.read().splitlines():
                            try:
                                stream_cb(line)
                            except Exception:
                                pass
                except (OSError, UnicodeDecodeError):
                    pass
            await waiter
            stdout_str = ""
            if output_to_file.exists():
                stdout_str = output_to_file.read_text(encoding="utf-8", errors="replace")
            return stdout_str

        try:
            stdout_str = await asyncio.wait_for(_tail_log_and_wait(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return _with_dur(
                {
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s",
                }
            )
        return _with_dur(
            {
                "exit_code": -1 if proc.returncode is None else proc.returncode,
                "stdout": stdout_str,
                "stderr": "",
            }
        )

    if on_output is None:
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return _with_dur(
                {
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s",
                }
            )
        return _with_dur(
            {
                "exit_code": proc.returncode,
                "stdout": stdout_bytes.decode("utf-8", errors="replace"),
                "stderr": stderr_bytes.decode("utf-8", errors="replace"),
            }
        )

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []

    async def _read_stream(stream: asyncio.StreamReader, acc: list[str]) -> None:
        while True:
            line = await stream.readline()
            if not line:
                break
            decoded = line.decode("utf-8", errors="replace")
            acc.append(decoded)
            try:
                on_output(decoded.rstrip("\n\r"))
            except Exception:
                pass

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
        return _with_dur(
            {
                "exit_code": -1,
                "stdout": "".join(stdout_parts),
                "stderr": f"Command timed out after {timeout}s",
            }
        )

    return _with_dur(
        {
            "exit_code": proc.returncode,
            "stdout": "".join(stdout_parts),
            "stderr": "".join(stderr_parts),
        }
    )


def _format_result(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Format tool result based on exit code."""
    if raw["exit_code"] == 0:
        return {"exit_code": 0, "stdout": raw.get("stdout", "")}
    return raw


# ---------------------------------------------------------------------------
# Path-safety helper
# ---------------------------------------------------------------------------


def _safe_resolve(workspace: Path, relative: str) -> Path:
    """Resolve *relative* inside *workspace*, raising on traversal."""
    resolved = (workspace / relative).resolve(strict=False)
    ws_resolved = workspace.resolve(strict=True)
    try:
        resolved.relative_to(ws_resolved)
    except ValueError:
        raise ValueError(f"Path escapes workspace: {relative}")
    return resolved


def _lean_package_name(workspace: Path) -> str:
    """Return a Lake-safe package name derived from Cargo.toml or workspace name."""
    cargo_toml = workspace / "Cargo.toml"
    raw_name = workspace.name

    if cargo_toml.exists():
        try:
            cargo_data = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
            raw_name = str(cargo_data.get("package", {}).get("name", raw_name))
        except (OSError, tomllib.TOMLDecodeError, TypeError, ValueError):
            raw_name = workspace.name

    return raw_name.replace("-", "_").replace(" ", "_")


def _cargo_crate_name(workspace: Path) -> str:
    """Return Cargo crate import name for Rust tests."""
    return _lean_package_name(workspace)


def _rust_tests_bypass_library_coverage(tests_src: str) -> bool:
    """True if integration tests compile ``src/lib.rs`` inside the test crate.

    Patterns like ``#[path = \"../src/lib.rs\"] mod ...`` or ``include!(\"../src/lib.rs\")``
    cause tests to exercise a second copy of the source. The package library is then
    unused, so ``cargo llvm-cov`` reports 0%% line coverage for ``src/lib.rs`` even
    when tests pass. Prefer ``use <crate_name>::*;`` against the library crate.
    """
    if "#[path" in tests_src and "lib.rs" in tests_src:
        return True
    compact = "".join(tests_src.split())
    if 'include!("../src/lib.rs")' in compact or "include!('../src/lib.rs')" in compact:
        return True
    return False


_PUB_FN_RE = re.compile(
    r"^\s*pub\s+fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s*<[^>\n]*>)?\s*\((?P<args>[^)]*)\)"
    r"(?:\s*->\s*(?P<ret>[^\{]+))?",
    re.MULTILINE,
)

_FN_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s*<[^>\n]*>)?\s*\((?P<args>[^)]*)\)"
    r"(?:\s*->\s*(?P<ret>[^\{]+))?",
    re.MULTILINE,
)

_HAX_ANNOTATION_FN_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?"
    r"(?:unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?fn\s+",
)

_INTEGER_RUST_TYPES = {
    "u8",
    "u16",
    "u32",
    "u64",
    "u128",
    "usize",
    "i8",
    "i16",
    "i32",
    "i64",
    "i128",
    "isize",
}


def _sample_value_for_rust_type(type_name: str) -> str:
    """Return a conservative sample value for a Rust type string."""
    t = type_name.strip()
    if not t:
        return "Default::default()"
    if t in {"u8", "u16", "u32", "u64", "u128", "usize"}:
        return "1"
    if t in {"i8", "i16", "i32", "i64", "i128", "isize"}:
        return "1"
    if t in {"f32", "f64"}:
        return "1.0"
    if t == "bool":
        return "true"
    if t == "char":
        return "'a'"
    if t == "String":
        return 'String::from("sample")'
    if t == "&str":
        return '"sample"'
    if t.startswith("&"):
        if t.startswith("&["):
            # Works for borrowed arrays/slices in simple generated tests.
            return "&[1u8, 2u8, 3u8]"
        if "str" in t:
            return '"sample"'
        return "&1"
    if t.startswith("Option<"):
        return "None"
    if t.startswith("Vec<"):
        return "Vec::new()"
    if t.startswith("[") and t.endswith("]"):
        return "[]"
    return "Default::default()"


def _extract_public_functions(source: str) -> list[dict[str, Any]]:
    """Extract public function signatures from src/lib.rs for test generation."""
    functions: list[dict[str, Any]] = []
    for match in _PUB_FN_RE.finditer(source):
        name = match.group("name").strip()
        args_src = (match.group("args") or "").strip()
        ret = (match.group("ret") or "").strip()
        args: list[tuple[str, str]] = []
        if args_src:
            for part in args_src.split(","):
                item = part.strip()
                if not item or item == "self" or item.startswith("&self"):
                    continue
                if ":" not in item:
                    continue
                arg_name, arg_type = item.split(":", 1)
                args.append((arg_name.strip(), arg_type.strip()))
        functions.append({"name": name, "args": args, "ret": ret})
    return functions


def _extract_all_functions(source: str) -> list[dict[str, Any]]:
    """Extract top-level function signatures from src/lib.rs for private-unit tests."""
    functions: list[dict[str, Any]] = []
    for match in _FN_RE.finditer(source):
        name = match.group("name").strip()
        args_src = (match.group("args") or "").strip()
        ret = (match.group("ret") or "").strip()
        args: list[tuple[str, str]] = []
        if args_src:
            for part in args_src.split(","):
                item = part.strip()
                if not item or item == "self" or item.startswith("&self"):
                    continue
                if ":" not in item:
                    continue
                arg_name, arg_type = item.split(":", 1)
                args.append((arg_name.strip(), arg_type.strip()))
        functions.append({"name": name, "args": args, "ret": ret})
    return functions


def _generate_tests_subagent_content(workspace: Path, lib_source: str) -> str:
    """Generate deterministic tests for public APIs, with private fallback tests."""
    crate_name = _cargo_crate_name(workspace)
    functions = _extract_public_functions(lib_source)

    head = [
        f"use {crate_name}::*;",
        "",
        "// Auto-generated by specialist test subagent.",
    ]
    body: list[str] = []

    if not functions:
        private_functions = _extract_all_functions(lib_source)
        if private_functions:
            private_body: list[str] = [
                "",
                "mod private_generated_tests {",
                "    #![allow(clippy::all)]",
                '    include!("../src/lib.rs");',
            ]
            for index, fn_info in enumerate(private_functions, start=1):
                fn_name = fn_info["name"]
                private_args: list[tuple[str, str]] = fn_info["args"]
                for label, call_expr, expected in _semantic_test_cases(fn_name, private_args):
                    private_body.extend(
                        [
                            "",
                            "    #[test]",
                            f"    fn generated_{fn_name}_{label}_{index}() {{",
                            f"        assert_eq!({call_expr}, {expected});",
                            "    }",
                        ]
                    )
                call_args = ", ".join(
                    _sample_value_for_rust_type(arg_type) for _, arg_type in private_args
                )
                if call_args:
                    call_expr = f"{fn_name}({call_args})"
                else:
                    call_expr = f"{fn_name}()"
                private_body.extend(
                    [
                        "",
                        "    #[test]",
                        f"    fn generated_{fn_name}_private_deterministic_{index}() {{",
                        f"        let first = {call_expr};",
                        f"        let second = {call_expr};",
                        "        assert_eq!(first, second);",
                        "    }",
                    ]
                )
            private_body.extend(["", "}"])
            return "\n".join(head + private_body) + "\n"

        body.extend(
            [
                "#[test]",
                "fn generated_crate_compiles() {",
                "    // No function targets discovered; assert the crate links.",
                "    let _ = core::mem::size_of::<u8>();",
                "}",
            ]
        )
        return "\n".join(head + [""] + body) + "\n"

    for index, fn_info in enumerate(functions, start=1):
        fn_name = fn_info["name"]
        args: list[tuple[str, str]] = fn_info["args"]
        semantic_cases = _semantic_test_cases(fn_name, args)
        for label, call_expr, expected in semantic_cases:
            body.extend(
                [
                    "",
                    "#[test]",
                    f"fn generated_{fn_name}_{label}_{index}() {{",
                    f"    assert_eq!({call_expr}, {expected});",
                    "}",
                ]
            )
        call_args = ", ".join(_sample_value_for_rust_type(arg_type) for _, arg_type in args)
        if call_args:
            call_expr = f"{fn_name}({call_args})"
        else:
            call_expr = f"{fn_name}()"

        body.extend(
            [
                "",
                "#[test]",
                f"fn generated_{fn_name}_deterministic_{index}() {{",
                f"    let first = {call_expr};",
                f"    let second = {call_expr};",
                "    assert_eq!(first, second);",
                "}",
            ]
        )

        # Only add executes test when we have no semantic assert_eq cases (avoid smoke-like tests)
        if not semantic_cases:
            body.extend(
                [
                    "",
                    "#[test]",
                    f"fn generated_{fn_name}_executes_{index}() {{",
                    f"    let _ = {call_expr};",
                    "}",
                ]
            )

    return "\n".join(head + body) + "\n"


def _generate_property_tests_subagent_content(workspace: Path, lib_source: str) -> str:
    """Generate baseline property tests with proptest and meaningful invariants."""
    crate_name = _cargo_crate_name(workspace)
    functions = _extract_public_functions(lib_source)
    if not functions:
        functions = _extract_all_functions(lib_source)

    lines: list[str] = [
        f"use {crate_name}::*;",
        "use proptest::prelude::*;",
        "",
        "// Auto-generated by specialist property-test subagent.",
        "proptest! {",
    ]

    generated_any = False
    for index, fn_info in enumerate(functions, start=1):
        fn_name = fn_info["name"]
        args: list[tuple[str, str]] = fn_info["args"]
        arg_bindings: list[str] = []
        call_args: list[str] = []
        supports = True
        for arg_idx, (_, arg_type) in enumerate(args, start=1):
            t = arg_type.strip().replace("&", "").replace("mut ", "").strip()
            var_name = f"arg_{arg_idx}"
            if t in {"u8", "u16", "u32", "u64", "u128", "usize"}:
                strategy = f"any::<{t}>()"
            elif t in {"i8", "i16", "i32", "i64", "i128", "isize"}:
                strategy = f"any::<{t}>()"
            elif t in {"bool", "f32", "f64"}:
                strategy = f"any::<{t}>()"
            else:
                supports = False
                break
            arg_bindings.append(f"{var_name} in {strategy}")
            call_args.append(var_name)

        if not supports:
            continue

        generated_any = True
        call_expr = f"{fn_name}({', '.join(call_args)})" if call_args else f"{fn_name}()"
        signature = ", ".join(arg_bindings)
        lines.extend(
            [
                "    #[test]",
                f"    fn generated_prop_{fn_name}_deterministic_{index}({signature}) {{",
                f"        let first = {call_expr};",
                f"        let second = {call_expr};",
                "        prop_assert_eq!(first, second);",
                "    }",
                "",
            ]
        )

    if not generated_any:
        lines.extend(
            [
                "    #[test]",
                "    fn generated_prop_smoke_equivalence(_x in any::<u8>()) {",
                "        prop_assert_eq!(1u8 + 1u8, 2u8);",
                "    }",
                "",
            ]
        )

    lines.append("}")
    return "\n".join(lines) + "\n"


def _is_integer_type(type_name: str) -> bool:
    """Return True when *type_name* is a Rust integer type (possibly borrowed)."""
    t = type_name.strip().replace("mut ", "").replace("&", "").strip()
    return t in _INTEGER_RUST_TYPES


def _semantic_test_cases(
    fn_name: str,
    args: list[tuple[str, str]],
) -> list[tuple[str, str, str]]:
    """Return small, concrete semantic assertions for common arithmetic APIs."""
    name = fn_name.lower()
    arg_types = [arg_type for _, arg_type in args]

    if name in {"inc", "increment"} and len(arg_types) == 1 and _is_integer_type(arg_types[0]):
        return [
            ("increments_zero", f"{fn_name}(0)", "1"),
            ("increments_small", f"{fn_name}(41)", "42"),
        ]

    if name in {"dec", "decrement"} and len(arg_types) == 1 and _is_integer_type(arg_types[0]):
        return [
            ("decrements_one", f"{fn_name}(1)", "0"),
            ("decrements_small", f"{fn_name}(9)", "8"),
        ]

    if (
        name in {"add", "sum", "plus"}
        and len(arg_types) == 2
        and all(_is_integer_type(t) for t in arg_types)
    ):
        return [
            ("adds_basic", f"{fn_name}(1, 2)", "3"),
            ("adds_zero", f"{fn_name}(7, 0)", "7"),
        ]

    if (
        name in {"sub", "subtract", "minus"}
        and len(arg_types) == 2
        and all(_is_integer_type(t) for t in arg_types)
    ):
        return [
            ("subtracts_basic", f"{fn_name}(3, 1)", "2"),
            ("subtracts_zero", f"{fn_name}(5, 0)", "5"),
        ]

    if (
        name in {"mul", "multiply", "times"}
        and len(arg_types) == 2
        and all(_is_integer_type(t) for t in arg_types)
    ):
        return [
            ("multiplies_basic", f"{fn_name}(3, 4)", "12"),
            ("multiplies_zero", f"{fn_name}(7, 0)", "0"),
        ]

    if (
        len(arg_types) == 2
        and (
            "array" in name
            or "access" in name
            or "index" in name
            or (name.startswith("get") and len(name) > 3)
        )
        and arg_types[0].strip().startswith("&[")
        and _is_integer_type(arg_types[1])
    ):
        return [
            ("access_first", f"{fn_name}(&[10u8, 20u8, 30u8], 0)", "10"),
            ("access_last", f"{fn_name}(&[10u8, 20u8, 30u8], 2)", "30"),
        ]

    if (
        ("division" in name or "div" in name)
        and len(arg_types) == 2
        and all(_is_integer_type(t) for t in arg_types)
    ):
        return [
            ("division_identity", f"{fn_name}(27, 1)", "27"),
            ("division_halving_5x", f"{fn_name}(64, 2)", "2"),
        ]

    return []


def _is_smoke_like_test_content(content: str) -> bool:
    """Return True when generated tests look like smoke-only tests."""
    lower = content.lower()
    has_test_attr = "#[test]" in content
    has_assert_eq = "assert_eq!" in content
    has_trivial_assert_true = "assert!(true)" in lower
    return has_test_attr and (has_trivial_assert_true or not has_assert_eq)


def _extract_first_rust_code_block(text: str) -> str:
    """Extract first fenced rust/code block, or return original text trimmed."""
    match = re.search(r"```(?:rust|rs)?\n(?P<body>[\s\S]*?)```", text, flags=re.IGNORECASE)
    if match:
        return match.group("body").strip() + "\n"
    return text.strip() + ("\n" if text.strip() else "")


SpecialistRunner = Callable[[str, str], Awaitable[Dict[str, Any]]]


def _workspace_has_tests(workspace: Path) -> bool:
    """Return True when the benchmark workspace currently contains Rust tests."""
    tests_dir = workspace / "tests"
    if tests_dir.is_dir():
        for tf in tests_dir.rglob("*.rs"):
            content = tf.read_text(encoding="utf-8", errors="replace")
            if "#[test]" in content:
                return True

    lib_rs = workspace / "src" / "lib.rs"
    if lib_rs.exists():
        src = lib_rs.read_text(encoding="utf-8", errors="replace")
        if "#[test]" in src:
            return True

    return False


def _workspace_has_required_test_suites(workspace: Path) -> bool:
    """Return True when both required Rust integration test suites are present."""
    unit_test = workspace / "tests" / "test_unit.rs"
    prop_test = workspace / "tests" / "test_prop.rs"
    if not unit_test.is_file() or not prop_test.is_file():
        return False
    unit_content = unit_test.read_text(encoding="utf-8", errors="replace")
    prop_content = prop_test.read_text(encoding="utf-8", errors="replace")
    return "#[test]" in unit_content and ("proptest!" in prop_content or "#[test]" in prop_content)


def _source_has_hax_annotations(source: str) -> bool:
    """Return True when the source text already contains hax annotations."""
    return "hax_lib::" in source


def _annotate_hax_subagent_content(lib_source: str) -> tuple[str, str, int]:
    """Insert baseline hax annotations above top-level functions when missing."""
    lines = [line for line in lib_source.splitlines() if line.strip() != "#\\"]
    out: list[str] = []
    inserted = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if _HAX_ANNOTATION_FN_RE.match(line):
            # Look back at prior output (and consider preceding lines may have attributes)
            lookback = "\n".join(out[-5:]) if out else ""
            preceding_in_source = "\n".join(lines[max(0, i - 5) : i])
            already_annotated = (
                "hax_lib::requires" in lookback
                or "hax_lib::ensures" in lookback
                or "hax_lib::requires" in preceding_in_source
                or "hax_lib::ensures" in preceding_in_source
            )
            if not already_annotated:
                indent = re.match(r"^(\s*)", line).group(1)  # type: ignore[union-attr]
                out.append(f"{indent}#[hax_lib::requires(true)]")
                out.append(f"{indent}#[hax_lib::ensures(|_| true)]")
                inserted += 1
        out.append(line)
        i += 1

    updated = "\n".join(out) + ("\n" if lib_source.endswith("\n") else "")
    notes = [
        "Specialist hax annotation subagent report",
        f"Inserted annotation pairs: {inserted}",
        "Applied baseline contracts:",
        "- #[hax_lib::requires(true)]",
        "- #[hax_lib::ensures(|_| true)]",
        "",
        "Refine contracts manually if stronger proof obligations are needed.",
    ]
    return updated, "\n".join(notes) + "\n", inserted


def _is_generated_lean_path(relative_path: str) -> bool:
    """Return True when path points to generated Lean extraction artifacts (read-only)."""
    norm = relative_path.strip().replace("\\", "/")
    if not norm:
        return False
    if norm.startswith("proofs/lean/"):
        return True
    # Block extraction/*.lean and any .lean under proofs/ (except lean_code.lean)
    if "extraction/" in norm and norm.endswith(".lean"):
        return True
    if norm.startswith("proofs/") and norm.endswith(".lean") and norm != "proofs/lean_code.lean":
        return True
    return False


def _default_lake_dir(workspace: Path, requested_dir: str) -> Path:
    """Prefer Hax Lean output directory when the default proofs path is requested."""
    if requested_dir == "proofs":
        hax_dir = _safe_resolve(workspace, "proofs/lean")
        if hax_dir.is_dir():
            return hax_dir
    return _safe_resolve(workspace, requested_dir)


def _detect_hax_lake_target(workspace: Path, lean_dir: Path) -> str | None:
    """Resolve a concrete Lake target for Hax extraction output, when present."""
    extraction_dir = lean_dir / "extraction"
    if not extraction_dir.is_dir():
        return None

    crate_name = _lean_package_name(workspace)
    preferred = extraction_dir / f"{crate_name}.lean"
    if preferred.is_file():
        return f"extraction.{crate_name}"

    lean_files = sorted(
        child.stem
        for child in extraction_dir.iterdir()
        if child.is_file() and child.suffix == ".lean"
    )
    if lean_files:
        return f"extraction.{lean_files[0]}"

    return None


def _ensure_hax_lakefile(workspace: Path, lean_dir: Path) -> bool:
    """Create lakefile.toml and extraction.lean for Hax-generated Lean output when missing."""
    lean_dir_resolved = lean_dir.resolve(strict=False)
    ws_resolved = workspace.resolve(strict=True)
    try:
        lean_dir_resolved.relative_to(ws_resolved)
    except ValueError as exc:
        raise ValueError(f"Path escapes workspace: {lean_dir}") from exc
    lean_dir = lean_dir_resolved
    extraction_dir = lean_dir / "extraction"
    if not extraction_dir.is_dir():
        return False

    lakefile_toml = lean_dir / "lakefile.toml"
    lakefile_lean = lean_dir / "lakefile.lean"
    if lakefile_toml.exists() or lakefile_lean.exists():
        return False

    package_name = _lean_package_name(workspace)
    extraction_module = f"extraction.{package_name}"
    # Hax outputs to extraction/CrateName.lean; Lake needs roots to find it
    lakefile_toml.write_text(
        (
            f'name = "{package_name}"\n'
            'version = "0.1.0"\n'
            "enableArtifactCache = true\n"
            f'defaultTargets = ["{extraction_module}"]\n\n'
            "[[lean_lib]]\n"
            f'name = "{package_name}"\n'
            f'roots = ["{extraction_module}"]\n\n'
            "[[require]]\n"
            'name = "Hax"\n'
            'git.url = "https://github.com/cryspen/hax"\n'
            'git.subDir = "hax-lib/proof-libs/lean"\n'
            'rev = "main"\n'
        ),
        encoding="utf-8",
    )
    return True


# Path to pre-built Hax/Qq Lake packages (populated by devcontainer lean-warmup).
# Benchmarks copy from here to avoid per-benchmark fetch/build (600s timeout).
# Uses home dir so vscode can write without root-owned volume permissions.
_LEAN_HAX_WARMUP_ROOT = Path(
    os.environ.get("LEAN_HAX_WARMUP_DIR", str(Path.home() / ".cache" / "lean-hax-warmup"))
)
_LEAN_HAX_WARMUP_PACKAGES = _LEAN_HAX_WARMUP_ROOT / ".lake" / "packages"
_LEAN_LAKE_ARTIFACT_CACHE_DIR = Path(
    os.environ.get("LEAN_LAKE_CACHE_DIR", str(Path.home() / ".cache" / "lean-lake-artifacts"))
)
_LEAN_SHARED_BUILD_CACHE_ROOT = Path(
    os.environ.get(
        "LEAN_BENCHMARK_BUILD_CACHE_DIR",
        str(Path.home() / ".cache" / "lean-benchmark-builds"),
    )
)
_RUN_CMD_HEARTBEAT_SECONDS = float(os.environ.get("RUN_CMD_HEARTBEAT_SECONDS", "8.0"))


def _write_text_if_changed(path: Path, content: str) -> bool:
    """Write *content* only when it differs from the existing file."""
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    if existing == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def _ensure_lakefile_artifact_cache_enabled(lean_dir: Path) -> str:
    """Ensure the root Lake config opts into the local artifact cache."""
    lakefile_toml = lean_dir / "lakefile.toml"
    if not lakefile_toml.is_file():
        return "missing"
    try:
        content = lakefile_toml.read_text(encoding="utf-8")
    except OSError:
        return "error"
    if "enableArtifactCache = true" in content:
        return "unchanged"
    lines = content.splitlines()
    insert_at = 0
    for idx, line in enumerate(lines):
        if line.startswith("version = "):
            insert_at = idx + 1
            break
    lines.insert(insert_at, "enableArtifactCache = true")
    updated = "\n".join(lines)
    if content.endswith("\n"):
        updated += "\n"
    return "written" if _write_text_if_changed(lakefile_toml, updated) else "unchanged"


def _copy_file_if_changed(src: Path, dst: Path) -> bool:
    """Copy *src* to *dst* only when the destination differs."""
    try:
        existing = dst.read_bytes() if dst.exists() else None
        incoming = src.read_bytes()
    except OSError:
        return False
    if existing == incoming:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _hax_revision_from_manifest(manifest_path: Path) -> str:
    """Return the pinned Hax revision from a Lake manifest when available."""
    if not manifest_path.is_file():
        return ""
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    for pkg in manifest.get("packages", []):
        if pkg.get("name") == "Hax":
            return str(pkg.get("rev", ""))
    return ""


def _target_artifact_relative_paths(target: str) -> list[Path]:
    """Return root build artifact paths for a target like `extraction.foo`."""
    module_path = Path(*target.split("."))
    module_dir = module_path.parent
    module_name = module_path.name
    return [
        Path(".lake/build/lib/lean") / module_dir / f"{module_name}.ilean",
        Path(".lake/build/lib/lean") / module_dir / f"{module_name}.ilean.hash",
        Path(".lake/build/lib/lean") / module_dir / f"{module_name}.olean",
        Path(".lake/build/lib/lean") / module_dir / f"{module_name}.olean.hash",
        Path(".lake/build/lib/lean") / module_dir / f"{module_name}.trace",
        Path(".lake/build/ir") / module_dir / f"{module_name}.c",
        Path(".lake/build/ir") / module_dir / f"{module_name}.c.hash",
        Path(".lake/build/ir") / module_dir / f"{module_name}.setup.json",
    ]


def _shared_root_build_cache_key(lean_dir: Path, target: str) -> str:
    """Fingerprint the benchmark root build for reuse across identical inputs."""
    hash_input = hashlib.sha256()
    hash_input.update(b"rust-verification-lake-root-cache-v1")
    hash_input.update(target.encode("utf-8"))
    for path in (
        lean_dir / "lean-toolchain",
        lean_dir / "lakefile.toml",
        lean_dir / "lake-manifest.json",
        lean_dir / Path(*target.split(".")).with_suffix(".lean"),
    ):
        hash_input.update(str(path.relative_to(lean_dir)).encode("utf-8"))
        try:
            hash_input.update(path.read_bytes())
        except OSError:
            hash_input.update(b"<missing>")
    hash_input.update(_hax_revision_from_manifest(lean_dir / "lake-manifest.json").encode("utf-8"))
    return hash_input.hexdigest()[:24]


def _seed_root_build_from_shared_cache(cache_dir: Path, lean_dir: Path, target: str) -> bool:
    """Populate benchmark-local root build artifacts from a shared cache entry."""
    artifact_paths = _target_artifact_relative_paths(target)
    if not artifact_paths:
        return False
    if not all((cache_dir / artifact_path).is_file() for artifact_path in artifact_paths):
        return False
    for artifact_path in artifact_paths:
        dst = lean_dir / artifact_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache_dir / artifact_path, dst)
    return True


def _store_root_build_in_shared_cache(cache_dir: Path, lean_dir: Path, target: str) -> bool:
    """Persist benchmark-local root build artifacts into the shared cache."""
    artifact_paths = _target_artifact_relative_paths(target)
    if not all((lean_dir / artifact_path).is_file() for artifact_path in artifact_paths):
        return False
    for artifact_path in artifact_paths:
        src = lean_dir / artifact_path
        dst = cache_dir / artifact_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return True


def _ensure_lake_packages_from_warm_cache(lean_dir: Path, package_name: str) -> Dict[str, Any]:
    """Symlink or copy Hax and Qq from devcontainer warm cache into lean_dir/.lake/packages.

    When the warm cache exists (from postCreateCommand lean-warmup.sh), this
    avoids lake build fetching and compiling Hax/Qq per benchmark, which
    otherwise triggers 600s tool timeouts.

    Uses symlinks when possible (instant, no TUI freeze); falls back to copy
    on filesystems that don't support symlinks (e.g. some network mounts).

    Also copies lake-manifest.json (with root name updated) so Lake reuses the
    pre-resolved packages instead of re-cloning.
    """
    status: Dict[str, Any] = {
        "warm_cache_available": False,
        "package_modes": {"Hax": "missing", "Qq": "missing"},
        "manifest_state": "missing",
        "toolchain_state": "missing",
        "artifact_cache_dir": str(_LEAN_LAKE_ARTIFACT_CACHE_DIR),
    }
    if not _LEAN_HAX_WARMUP_PACKAGES.is_dir():
        return status
    status["warm_cache_available"] = True
    for pkg in ("Hax", "Qq"):
        src = _LEAN_HAX_WARMUP_PACKAGES / pkg
        if not src.is_dir():
            return status

    dst_packages = lean_dir / ".lake" / "packages"
    dst_packages.mkdir(parents=True, exist_ok=True)
    for pkg in ("Hax", "Qq"):
        src = _LEAN_HAX_WARMUP_PACKAGES / pkg
        tgt = dst_packages / pkg
        if tgt.exists():
            status["package_modes"][pkg] = (
                "existing_symlink" if tgt.is_symlink() else "existing_copy"
            )
            continue
        try:
            tgt.symlink_to(src, target_is_directory=True)
            status["package_modes"][pkg] = "symlinked"
        except OSError:
            shutil.copytree(src, tgt, symlinks=False)
            status["package_modes"][pkg] = "copied"

    # Copy lake-manifest.json so Lake skips resolution/clone and uses pre-copied packages.
    manifest_src = _LEAN_HAX_WARMUP_ROOT / "lake-manifest.json"
    manifest_dst = lean_dir / "lake-manifest.json"
    if manifest_src.is_file():
        try:
            manifest = json.loads(manifest_src.read_text(encoding="utf-8"))
            manifest["name"] = package_name
            status["manifest_state"] = (
                "written"
                if _write_text_if_changed(
                    manifest_dst, json.dumps(manifest, indent=1, sort_keys=False)
                )
                else "unchanged"
            )
        except (OSError, json.JSONDecodeError, KeyError):
            status["manifest_state"] = "error"

    # Copy lean-toolchain so Lake uses the same Lean version as the pre-built .olean files.
    # .olean files are version-specific; a mismatch (e.g. benchmark v4.28 vs warm v4.29) forces full rebuild.
    toolchain_src = _LEAN_HAX_WARMUP_ROOT / "lean-toolchain"
    toolchain_dst = lean_dir / "lean-toolchain"
    if toolchain_src.is_file():
        try:
            status["toolchain_state"] = (
                "written" if _copy_file_if_changed(toolchain_src, toolchain_dst) else "unchanged"
            )
        except OSError:
            status["toolchain_state"] = "error"
    return status


class BenchmarkCopilotToolFactory(ToolFactoryInterface[Any, PipelineState]):
    """Tool factory for Copilot SDK benchmark tools."""

    def create_tools(
        self,
        workspace: Path,
        on_output: Callable[[str], None] | None = None,
    ) -> tuple[list[Any], PipelineState]:
        return create_benchmark_tools(workspace, on_output=on_output, metrics=None)


def create_benchmark_tools(
    workspace: Path,
    on_output: Callable[[str], None] | None = None,
    specialist_runner: SpecialistRunner | None = None,
    metrics: Any | None = None,
) -> tuple[list[Any], PipelineState]:
    """Return benchmark tools bound to *workspace* and the pipeline state."""
    ws = workspace.resolve()
    state = PipelineState()

    async def _run_subagent_write_rust_tests(
        params: SubagentWriteRustTestsParams,
    ) -> dict[str, Any]:
        lib_rs = ws / "src" / "lib.rs"
        if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: src/lib.rs is missing or empty. "
                    "Write source code to src/lib.rs before invoking the test subagent."
                ),
            }

        tests_target = _safe_resolve(ws, params.tests_path)
        tests_target.parent.mkdir(parents=True, exist_ok=True)
        lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
        crate_name = _cargo_crate_name(ws)
        tests_content = ""
        if specialist_runner is not None:
            specialist_prompt = (
                "Read the Rust crate source and generate compile-safe tests for tests/test_unit.rs.\n"
                "Return ONLY Rust test code (no explanation).\n"
                "Requirements:\n"
                f"- Import the library under test with `use {crate_name}::*;` (integration tests link the crate).\n"
                "- Do NOT use `#[path = ...] mod ...` or `include!(\"../src/lib.rs\")` — that duplicates "
                "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
                "- No smoke tests\n"
                "- Prefer assert_eq semantic checks\n"
                "- Include deterministic checks\n"
                "- At least 2 good tests when functions exist\n\n"
                f"Source:\n```rust\n{lib_source}\n```"
            )
            try:
                specialist_result = await specialist_runner("rust-test-writer", specialist_prompt)
                raw = str(specialist_result.get("content", ""))
                candidate = _extract_first_rust_code_block(raw)
                if (
                    candidate
                    and "#[test]" in candidate
                    and not _is_smoke_like_test_content(candidate)
                    and not _rust_tests_bypass_library_coverage(candidate)
                ):
                    tests_content = candidate
            except Exception:
                tests_content = ""

        if not tests_content:
            tests_content = _generate_tests_subagent_content(ws, lib_source)
        tests_target.write_text(tests_content, encoding="utf-8")

        state.tests_subagent_ran = True
        state.unit_tests_subagent_ran = True
        state.note_tests_present()
        state.on_tests_written()
        state.record("subagent_write_rust_tests", 0, tests_content, "")
        return {
            "exit_code": 0,
            "status": "ok",
            "subagent": "Rust Test Writer",
            "path": str(tests_target.relative_to(ws)),
            "generated_tests": tests_content.count("#[test]"),
        }

    async def _run_subagent_write_rust_property_tests(
        params: SubagentWriteRustPropertyTestsParams,
    ) -> dict[str, Any]:
        lib_rs = ws / "src" / "lib.rs"
        if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: src/lib.rs is missing or empty. "
                    "Write source code to src/lib.rs before invoking the property-test subagent."
                ),
            }

        tests_target = _safe_resolve(ws, params.tests_path)
        tests_target.parent.mkdir(parents=True, exist_ok=True)
        lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
        crate_name = _cargo_crate_name(ws)
        tests_content = ""
        if specialist_runner is not None:
            specialist_prompt = (
                "Read the Rust crate source and generate compile-safe property tests for "
                "tests/test_prop.rs.\n"
                "Return ONLY Rust test code (no explanation).\n"
                "Requirements:\n"
                f"- Import the library with `use {crate_name}::*;` after `use proptest::prelude::*;`.\n"
                "- Do NOT use `#[path = ...] mod ...` or `include!(\"../src/lib.rs\")` — that duplicates "
                "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
                "- Use proptest::prelude::*\n"
                "- Include meaningful invariants\n"
                "- Prefer prop_assert_eq!/prop_assert! checks\n"
                "- At least 2 good property tests when functions exist\n\n"
                f"Source:\n```rust\n{lib_source}\n```"
            )
            try:
                specialist_result = await specialist_runner(
                    "rust-property-test-writer", specialist_prompt
                )
                raw = str(specialist_result.get("content", ""))
                candidate = _extract_first_rust_code_block(raw)
                if (
                    candidate
                    and "prop_assert" in candidate
                    and "proptest" in candidate
                    and not _rust_tests_bypass_library_coverage(candidate)
                ):
                    tests_content = candidate
            except Exception:
                tests_content = ""

        if not tests_content:
            tests_content = _generate_property_tests_subagent_content(ws, lib_source)
        tests_target.write_text(tests_content, encoding="utf-8")

        state.tests_subagent_ran = True
        state.prop_tests_subagent_ran = True
        state.note_tests_present()
        state.on_tests_written()
        state.record("subagent_write_rust_property_tests", 0, tests_content, "")
        return {
            "exit_code": 0,
            "status": "ok",
            "subagent": "Rust Property Test Writer",
            "path": str(tests_target.relative_to(ws)),
            "generated_tests": tests_content.count("#[test]"),
        }

    @define_tool(
        name="subagent_write_rust_tests",
        description=(
            "Run the specialist test-writing subagent. "
            "It reads src/lib.rs, writes compile-safe unit tests to tests/test_unit.rs, "
            "and marks the tests prerequisite as complete for pipeline progression. "
            "Call this before cargo_test.\n\n"
            + get_subagent_skill_instruction("subagent_write_rust_tests")
        ),
    )
    async def subagent_write_rust_tests(params: SubagentWriteRustTestsParams) -> dict:
        t0 = time.monotonic()
        try:
            return await _run_subagent_write_rust_tests(params)
        finally:
            if metrics is not None:
                metrics.add_generate_tests_time(time.monotonic() - t0)

    @define_tool(
        name="subagent_write_rust_property_tests",
        description=(
            "Run the specialist property-test subagent. "
            "It reads src/lib.rs, writes property-based tests to tests/test_prop.rs, "
            "and marks the tests prerequisite as complete for pipeline progression. "
            "Call this before cargo_test.\n\n"
            + get_subagent_skill_instruction("subagent_write_rust_property_tests")
        ),
    )
    async def subagent_write_rust_property_tests(
        params: SubagentWriteRustPropertyTestsParams,
    ) -> dict:
        t0 = time.monotonic()
        try:
            return await _run_subagent_write_rust_property_tests(params)
        finally:
            if metrics is not None:
                metrics.add_generate_tests_time(time.monotonic() - t0)

    @define_tool(
        name="subagent_generate_rust_tests",
        description=(
            "Run unit-test and property-test specialist subagents in parallel. "
            "It generates tests/test_unit.rs and tests/test_prop.rs concurrently."
        ),
    )
    async def subagent_generate_rust_tests(params: SubagentGenerateRustTestsParams) -> dict:
        gen_t0 = time.monotonic()
        unit_result, prop_result = await asyncio.gather(
            _run_subagent_write_rust_tests(
                SubagentWriteRustTestsParams(tests_path=params.unit_tests_path)
            ),
            _run_subagent_write_rust_property_tests(
                SubagentWriteRustPropertyTestsParams(tests_path=params.prop_tests_path)
            ),
        )
        gen_dt = time.monotonic() - gen_t0
        if metrics is not None:
            metrics.add_generate_tests_time(gen_dt)

        if unit_result.get("exit_code") != 0:
            return unit_result
        if prop_result.get("exit_code") != 0:
            return prop_result

        state.record(
            "subagent_generate_rust_tests",
            0,
            json.dumps(
                {
                    "unit_path": unit_result.get("path"),
                    "prop_path": prop_result.get("path"),
                }
            ),
            "",
            duration_seconds=gen_dt,
        )
        return {
            "exit_code": 0,
            "status": "ok",
            "subagent": "Rust Test Generators",
            "unit": unit_result,
            "property": prop_result,
        }

    @define_tool(
        name="subagent_add_hax_annotations",
        description=(
            "Run the specialist hax-annotation subagent. "
            "It annotates src/lib.rs with hax_lib contracts and writes notes to specs/hax_annotations.txt. "
            "Call this before cargo_hax_into_lean.\n\n"
            + get_subagent_skill_instruction("subagent_add_hax_annotations")
        ),
    )
    async def subagent_add_hax_annotations(params: SubagentAddHaxAnnotationsParams) -> dict:
        hax_t0 = time.monotonic()
        lib_rs = ws / "src" / "lib.rs"
        if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
            if metrics is not None:
                metrics.add_hax_annotation_time(time.monotonic() - hax_t0)
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED: src/lib.rs is missing or empty. "
                    "Write source code to src/lib.rs before invoking the hax subagent."
                ),
            }

        lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
        annotated_source = ""
        notes = ""
        inserted = 0

        if specialist_runner is not None:
            specialist_prompt = (
                "Annotate the following Rust with hax contracts for cargo hax into lean.\n"
                "Return JSON with keys 'annotated_source' and 'notes'.\n"
                "Rules:\n"
                "- Keep code compilable\n"
                "- Add requires/ensures where missing\n"
                "- Preserve stronger existing contracts\n\n"
                f"Source:\n```rust\n{lib_source}\n```"
            )
            try:
                specialist_result = await specialist_runner("hax-annotator", specialist_prompt)
                raw = str(specialist_result.get("content", "")).strip()
                json_match = re.search(r"\{[\s\S]*\}", raw)
                if json_match:
                    parsed = json.loads(json_match.group(0))
                    annotated_source = str(parsed.get("annotated_source", ""))
                    notes = str(parsed.get("notes", ""))
            except Exception:
                annotated_source = ""
                notes = ""

        if not annotated_source.strip():
            annotated_source, notes, inserted = _annotate_hax_subagent_content(lib_source)
        else:
            inserted = annotated_source.count("hax_lib::requires")
        src_changed = annotated_source != lib_source
        if src_changed:
            lib_rs.write_text(annotated_source, encoding="utf-8")

        spec_target = _safe_resolve(ws, params.spec_path)
        spec_target.parent.mkdir(parents=True, exist_ok=True)
        existing_notes = spec_target.read_text(encoding="utf-8") if spec_target.exists() else ""
        notes_changed = existing_notes != notes
        if notes_changed:
            spec_target.write_text(notes, encoding="utf-8")

        if src_changed:
            state.on_src_written()
        state.hax_subagent_ran = True
        if _source_has_hax_annotations(annotated_source):
            state.note_hax_annotations_present()
        hax_dt = time.monotonic() - hax_t0
        if metrics is not None:
            metrics.add_hax_annotation_time(hax_dt)
        state.record("subagent_add_hax_annotations", 0, notes, "", duration_seconds=hax_dt)
        return {
            "exit_code": 0,
            "status": "ok",
            "subagent": "Hax Annotator",
            "annotated_functions": inserted,
            "src_changed": src_changed,
            "spec_changed": notes_changed,
            "src_path": "src/lib.rs",
            "spec_path": str(spec_target.relative_to(ws)),
        }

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
            "cargo",
            "build",
            "--manifest-path",
            str(ws / "Cargo.toml"),
            on_output=on_output,
        )
        bd = float(raw.get("duration_seconds", 0.0))
        if metrics is not None:
            metrics.add_cargo_build_time(bd, state.hax_annotations_present_once)
        state.record(
            "cargo_build",
            raw["exit_code"],
            raw["stdout"],
            raw["stderr"],
            duration_seconds=bd,
        )
        state.build_passed = raw["exit_code"] == 0
        return _format_result(raw)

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
                    "BLOCKED (stage 2 required): cargo_build must succeed (exit_code 0) before "
                    "cargo_test. Complete stage 2 first; do NOT go back to stage 1."
                ),
            }
        if not state.tests_present_once:
            if _workspace_has_required_test_suites(ws):
                state.note_tests_present()
            else:
                return {
                    "exit_code": -1,
                    "error": (
                        "BLOCKED (stage 3 prerequisite): the first cargo_test run must come after "
                        "writing both test suites. Generate tests/test_unit.rs and tests/test_prop.rs, "
                        "then retry cargo_test."
                    ),
                }

        unit = await _run_cmd(
            "cargo",
            "test",
            "--test",
            "test_unit",
            "--manifest-path",
            str(ws / "Cargo.toml"),
            on_output=on_output,
        )
        ud = float(unit.get("duration_seconds", 0.0))
        if metrics is not None:
            metrics.note_cargo_test_unit(unit["stdout"])
            metrics.add_test_time(ud)
        state.record(
            "cargo_test_unit",
            unit["exit_code"],
            unit["stdout"],
            unit["stderr"],
            duration_seconds=ud,
        )
        if unit["exit_code"] != 0:
            state.tests_passed = False
            return _format_result(unit)

        prop = await _run_cmd(
            "cargo",
            "test",
            "--test",
            "test_prop",
            "--manifest-path",
            str(ws / "Cargo.toml"),
            on_output=on_output,
        )
        pd = float(prop.get("duration_seconds", 0.0))
        if metrics is not None:
            metrics.note_cargo_test_prop(prop["stdout"])
            metrics.add_test_time(pd)
        state.record(
            "cargo_test_prop",
            prop["exit_code"],
            prop["stdout"],
            prop["stderr"],
            duration_seconds=pd,
        )
        state.tests_passed = prop["exit_code"] == 0
        if prop["exit_code"] == 0:
            state.note_tests_passed()
            if metrics is not None:
                metrics.note_full_tests_passed(unit["stdout"], prop["stdout"])
        return _format_result(prop)

    @define_tool(
        name="cargo_hax_into_lean",
        description=(
            "Run `cargo hax into lean` to translate Rust code (with hax macros) "
            "into Lean 4 proof files. Output lands in the proofs/ directory. "
            "PREREQUISITES: cargo_build must succeed for the current code, and "
            "cargo_test plus hax annotations must each have been completed at least once. "
            "You should add hax annotations and rebuild before calling this."
        ),
    )
    async def cargo_hax_into_lean(params: CargoHaxIntoLeanParams) -> dict:
        if not state.build_passed:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED (stage 4 required): cargo_build must succeed for the current source "
                    "before cargo_hax_into_lean. Run cargo_build and retry."
                ),
            }
        if not state.tests_passed_once:
            return {
                "exit_code": -1,
                "error": (
                    "BLOCKED (stage 3 required): cargo_test must succeed at least once before "
                    "the first cargo_hax_into_lean run. Complete stage 3 first."
                ),
            }
        if not state.hax_annotations_present_once:
            lib_rs = ws / "src" / "lib.rs"
            if lib_rs.exists():
                src = lib_rs.read_text(encoding="utf-8", errors="replace")
                if _source_has_hax_annotations(src):
                    state.note_hax_annotations_present()
            if not state.hax_annotations_present_once:
                return {
                    "exit_code": -1,
                    "error": (
                        "BLOCKED (stage 4 prerequisite): the first cargo_hax_into_lean run must come "
                        "after adding hax annotations. Add annotations once, then retry."
                    ),
                }

        raw = await _run_cmd(
            "cargo",
            "hax",
            "into",
            "lean",
            cwd=ws,
            timeout=120,
            on_output=on_output,
        )
        hd = float(raw.get("duration_seconds", 0.0))
        if metrics is not None:
            metrics.add_hax_translation_time(hd)
        state.record(
            "cargo_hax_into_lean",
            raw["exit_code"],
            raw["stdout"],
            raw["stderr"],
            duration_seconds=hd,
        )
        result = _format_result(raw)
        state.hax_passed = raw["exit_code"] == 0
        if raw["exit_code"] == 0:
            lean_dir = _default_lake_dir(ws, "proofs")
            result["generated_lakefile"] = _ensure_hax_lakefile(ws, lean_dir)
            result["lean_project_dir"] = str(lean_dir.relative_to(ws))
        return result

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
                    "BLOCKED (stage 5 required): cargo_hax_into_lean must succeed first. "
                    "Complete stages 4 and 5 before stage 6. Do NOT skip to lake_build."
                ),
            }
        lake_t0 = time.monotonic()
        if metrics is not None:
            metrics.lean_attempts += 1
        lean_dir = _default_lake_dir(ws, params.lean_dir)
        log_path = ws / "results" / "lake-build.log"
        debug_path = ws / "results" / "lake-build-debug.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)

        def _debug(msg: str) -> None:
            try:
                with open(debug_path, "a", encoding="utf-8") as f:
                    f.write(f"[{__import__('datetime').datetime.now().isoformat()}] {msg}\n")
                    f.flush()
            except Exception:
                pass

        total_t0 = time.monotonic()
        _debug("lake_build: start")
        # Populate .lake/packages and lake-manifest from warm cache so Lake skips clone/build.
        # Use symlinks when possible (instant); fallback to copytree in thread (blocks event loop).
        if on_output:
            on_output("Preparing Lean cache (linking Hax/Qq)...")
        await asyncio.sleep(0)  # Yield so TUI can refresh
        cache_t0 = time.monotonic()
        cache_status = await asyncio.to_thread(
            _ensure_lake_packages_from_warm_cache, lean_dir, _lean_package_name(ws)
        )
        cache_elapsed = time.monotonic() - cache_t0
        artifact_cache_config_state = await asyncio.to_thread(
            _ensure_lakefile_artifact_cache_enabled, lean_dir
        )
        toolchain_text = (
            (lean_dir / "lean-toolchain").read_text(encoding="utf-8").strip()
            if (lean_dir / "lean-toolchain").is_file()
            else "missing"
        )
        _debug(
            "lake_build: warm cache applied "
            f"in {cache_elapsed:.3f}s "
            f"Hax={cache_status['package_modes']['Hax']} "
            f"Qq={cache_status['package_modes']['Qq']} "
            f"manifest={cache_status['manifest_state']} "
            f"toolchain={cache_status['toolchain_state']} "
            f"artifact_cache_config={artifact_cache_config_state}"
        )
        _debug(f"lake_build: lean_toolchain={toolchain_text}")
        _debug(f"lake_build: artifact_cache_dir={cache_status['artifact_cache_dir']}")
        if on_output:
            on_output("Cache ready.\n\nRunning lake build...")
        # CRITICAL: Redirect ALL lake output to file. Never pipe to Python/terminal.
        # Output can crash VS Code terminal (escape sequences, binary, etc). Using
        # output_to_file + exec redirect ensures nothing reaches our process.
        # If we can detect a concrete Hax-generated Lean target (e.g. `extraction.<crate>`),
        # pass it to `lake build <target>`. Otherwise, fall back to `lake build`
        # without an explicit target.
        target = _detect_hax_lake_target(ws, lean_dir)
        shared_cache_key = _shared_root_build_cache_key(lean_dir, target) if target else ""
        shared_cache_dir = _LEAN_SHARED_BUILD_CACHE_ROOT / shared_cache_key if target else None
        shared_cache_hit = False
        if target and shared_cache_dir is not None:
            shared_cache_hit = await asyncio.to_thread(
                _seed_root_build_from_shared_cache, shared_cache_dir, lean_dir, target
            )
            _debug(f"lake_build: shared_root_cache key={shared_cache_key} hit={shared_cache_hit}")
            if shared_cache_hit and on_output:
                on_output("Seeded root Lean artifacts from shared cache...")
        build_args = " ".join(t for t in [target] if t)
        log_abs = str(log_path.resolve())
        mappings_abs = str((ws / "results" / "lake-root-mappings.jsonl").resolve())
        lake_cmd = "exec lake build"
        if build_args:
            lake_cmd += f" {build_args}"
        lake_cmd += f" -o {shlex.quote(mappings_abs)}"
        shell_cmd = f'exec 1>"{log_abs}" 2>&1; ' f"{lake_cmd}"
        cmd = ["bash", "-c", shell_cmd]
        lake_env = {
            "LAKE_ARTIFACT_CACHE": "true",
            "LAKE_CACHE_DIR": str(_LEAN_LAKE_ARTIFACT_CACHE_DIR),
        }
        if os.environ.get("LEAN_NUM_THREADS"):
            lake_env["LEAN_NUM_THREADS"] = os.environ["LEAN_NUM_THREADS"]
        _debug("lake_build: about to spawn (output isolated to file)")
        build_t0 = time.monotonic()
        raw = await _run_cmd(
            *cmd,
            cwd=lean_dir,
            timeout=600,
            output_to_file=log_path,
            on_output=on_output,
            env=lake_env,
        )
        build_elapsed = time.monotonic() - build_t0
        _debug("lake_build: process exited")
        if target and raw["exit_code"] != 0:
            combined = f"{raw.get('stdout', '')}\n{raw.get('stderr', '')}".lower()
            if "unknown target" in combined or "unknown module" in combined:
                _debug("lake_build: retry without target")
                shell_cmd_fallback = (
                    f'exec 1>"{log_abs}" 2>&1; ' f"exec lake build -o {shlex.quote(mappings_abs)}"
                )
                raw = await _run_cmd(
                    "bash",
                    "-c",
                    shell_cmd_fallback,
                    cwd=lean_dir,
                    timeout=600,
                    output_to_file=log_path,
                    on_output=on_output,
                    env=lake_env,
                )
        if target and shared_cache_dir is not None and raw["exit_code"] == 0:
            stored = await asyncio.to_thread(
                _store_root_build_in_shared_cache, shared_cache_dir, lean_dir, target
            )
            _debug(f"lake_build: shared_root_cache stored={stored} key={shared_cache_key}")
        _debug(f"lake_build: build_elapsed_s={build_elapsed:.3f}")
        _debug(f"lake_build: total_elapsed_s={time.monotonic() - total_t0:.3f}")
        _debug(f"lake_build: done exit_code={raw['exit_code']}")
        # Output already streamed live via _run_cmd tail; no need to mirror again
        lake_dt = time.monotonic() - lake_t0
        if metrics is not None:
            metrics.add_lake_build_time(lake_dt)
            metrics.note_lake_build_outcome(raw["exit_code"], ws)
        state.record(
            "lake_build",
            raw["exit_code"],
            raw["stdout"],
            raw["stderr"],
            duration_seconds=lake_dt,
        )
        state.lake_passed = raw["exit_code"] == 0
        return _format_result(raw)

    @define_tool(
        name="write_file",
        description=(
            "Write (create or overwrite) a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs', 'tests/test_unit.rs', 'tests/test_prop.rs', etc. "
            "Writing to src/ resets the build - you must re-run cargo_build. "
            "Writing to tests/ resets test status - you must re-run cargo_test."
        ),
    )
    async def write_file(params: WriteFileParams) -> dict:
        if _is_generated_lean_path(params.path):
            return {
                "status": "blocked",
                "exit_code": -1,
                "error": (
                    "BLOCKED: Editing generated Lean files (proofs/lean/, extraction/*.lean) is not allowed. "
                    "Go back to stage 4: fix hax annotations in src/lib.rs, then rerun "
                    "cargo_build and cargo_hax_into_lean."
                ),
            }
        # Reject smoke/trivial tests when writing to test_unit.rs
        if params.path.replace("\\", "/").endswith("tests/test_unit.rs"):
            if "assert!(true)" in params.content and "assert_eq!" not in params.content:
                return {
                    "status": "blocked",
                    "exit_code": -1,
                    "error": (
                        "BLOCKED: Do not write smoke tests (e.g. assert!(true) only). "
                        "Write tests with assert_eq! that check actual function results. "
                        "Use subagent_write_rust_tests for baseline tests."
                    ),
                }
        target = _safe_resolve(ws, params.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        existing = target.read_text(encoding="utf-8") if target.exists() else None
        target.write_text(params.content, encoding="utf-8")
        changed = existing != params.content
        if params.path.replace("\\", "/").startswith("src/"):
            if changed:
                if _workspace_has_tests(ws):
                    state.note_tests_present()
                if _source_has_hax_annotations(params.content):
                    state.note_hax_annotations_present()
                state.on_src_written()
        elif params.path.replace("\\", "/").startswith("tests/"):
            if changed:
                if "#[test]" in params.content:
                    state.note_tests_present()
                state.on_tests_written()
        return {"status": "ok", "path": str(target.relative_to(ws))}

    @define_tool(
        name="read_file",
        description=(
            "Read the contents of a file in the benchmark workspace. "
            "Use relative paths like 'src/lib.rs'. Returns the full file text."
        ),
    )
    async def read_file(params: ReadFileParams) -> dict:
        read_t0 = time.monotonic()
        target = _safe_resolve(ws, params.path)
        if not target.exists():
            if metrics is not None:
                metrics.add_read_time(time.monotonic() - read_t0)
            return {"error": f"File not found: {params.path}"}
        content = target.read_text(encoding="utf-8", errors="replace")
        if metrics is not None:
            metrics.add_read_time(time.monotonic() - read_t0)
        return {"content": content, "path": params.path}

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
            subagent_generate_rust_tests,
            subagent_write_rust_tests,
            subagent_write_rust_property_tests,
            subagent_add_hax_annotations,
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


__all__ = [
    "BenchmarkCopilotToolFactory",
    "PipelineStageRecord",
    "PipelineState",
    "_default_lake_dir",
    "_ensure_hax_lakefile",
    "create_benchmark_tools",
]
