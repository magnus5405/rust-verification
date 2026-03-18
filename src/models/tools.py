"""SDK tool factories and benchmark tool implementations.

This module hosts the canonical benchmark tool implementation so it can be
reused by any model/SDK integration through a shared factory interface.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any, Callable, Dict, List

from copilot.tools import define_tool
from pydantic import BaseModel, Field

from src.models.model_interface import ToolFactoryInterface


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
	  cargo_build -> cargo_test -> cargo_hax_into_lean -> lake_build

	Writing to source files resets dependent stages so the AI must
	rebuild / retest before proceeding.
	"""

	build_passed: bool = False
	tests_passed: bool = False
	hax_passed: bool = False
	lake_passed: bool = False
	tests_subagent_ran: bool = False
	hax_subagent_ran: bool = False
	log: List[PipelineStageRecord] = field(default_factory=list)

	def on_src_written(self) -> None:
		"""Source code changed - rebuild required before anything else."""
		self.build_passed = False
		self.tests_passed = False
		self.hax_passed = False
		self.lake_passed = False
		self.hax_subagent_ran = False

	def on_tests_written(self) -> None:
		"""Test files changed - retest required."""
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
			"tests_subagent_ran": self.tests_subagent_ran,
			"hax_subagent_ran": self.hax_subagent_ran,
			"stages": [
				{"stage": r.stage, "exit_code": r.exit_code}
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
		default="tests/test_main.rs",
		description="Relative path where generated Rust tests will be written",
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


_PUB_FN_RE = re.compile(
	r"^\s*pub\s+fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\((?P<args>[^)]*)\)"
	r"(?:\s*->\s*(?P<ret>[^\{]+))?",
	re.MULTILINE,
)

_FN_RE = re.compile(
	r"^\s*(?:pub\s+)?fn\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\((?P<args>[^)]*)\)"
	r"(?:\s*->\s*(?P<ret>[^\{]+))?",
	re.MULTILINE,
)

_HAX_ANNOTATION_FN_RE = re.compile(
	r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?"
	r"(?:unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?fn\s+",
)

_INTEGER_RUST_TYPES = {
	"u8", "u16", "u32", "u64", "u128", "usize",
	"i8", "i16", "i32", "i64", "i128", "isize",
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
		return "String::from(\"sample\")"
	if t == "&str":
		return "\"sample\""
	if t.startswith("&"):
		if "str" in t:
			return "\"sample\""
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
				"    include!(\"../src/lib.rs\");",
			]
			for index, fn_info in enumerate(private_functions, start=1):
				fn_name = fn_info["name"]
				private_args: list[tuple[str, str]] = fn_info["args"]
				for label, call_expr, expected in _semantic_test_cases(fn_name, private_args):
					private_body.extend([
						"",
						"    #[test]",
						f"    fn generated_{fn_name}_{label}_{index}() {{",
						f"        assert_eq!({call_expr}, {expected});",
						"    }",
					])
				call_args = ", ".join(
					_sample_value_for_rust_type(arg_type) for _, arg_type in private_args
				)
				if call_args:
					call_expr = f"{fn_name}({call_args})"
				else:
					call_expr = f"{fn_name}()"
				private_body.extend([
					"",
					"    #[test]",
					f"    fn generated_{fn_name}_private_deterministic_{index}() {{",
					f"        let first = {call_expr};",
					f"        let second = {call_expr};",
					"        assert_eq!(first, second);",
					"    }",
				])
			private_body.extend(["", "}"])
			return "\n".join(head + private_body) + "\n"

		body.extend([
			"#[test]",
			"fn generated_crate_compiles() {",
			"    // No function targets discovered; assert the crate links.",
			"    let _ = core::mem::size_of::<u8>();",
			"}",
		])
		return "\n".join(head + [""] + body) + "\n"

	for index, fn_info in enumerate(functions, start=1):
		fn_name = fn_info["name"]
		args: list[tuple[str, str]] = fn_info["args"]
		semantic_cases = _semantic_test_cases(fn_name, args)
		for label, call_expr, expected in semantic_cases:
			body.extend([
				"",
				"#[test]",
				f"fn generated_{fn_name}_{label}_{index}() {{",
				f"    assert_eq!({call_expr}, {expected});",
				"}",
			])
		call_args = ", ".join(_sample_value_for_rust_type(arg_type) for _, arg_type in args)
		if call_args:
			call_expr = f"{fn_name}({call_args})"
		else:
			call_expr = f"{fn_name}()"

		body.extend([
			"",
			"#[test]",
			f"fn generated_{fn_name}_deterministic_{index}() {{",
			f"    let first = {call_expr};",
			f"    let second = {call_expr};",
			"    assert_eq!(first, second);",
			"}",
		])

		# Only add executes test when we have no semantic assert_eq cases (avoid smoke-like tests)
		if not semantic_cases:
			body.extend([
				"",
				"#[test]",
				f"fn generated_{fn_name}_executes_{index}() {{",
				f"    let _ = {call_expr};",
				"}",
			])

	return "\n".join(head + body) + "\n"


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

	if name in {"add", "sum", "plus"} and len(arg_types) == 2 and all(
		_is_integer_type(t) for t in arg_types
	):
		return [
			("adds_basic", f"{fn_name}(1, 2)", "3"),
			("adds_zero", f"{fn_name}(7, 0)", "7"),
		]

	if name in {"sub", "subtract", "minus"} and len(arg_types) == 2 and all(
		_is_integer_type(t) for t in arg_types
	):
		return [
			("subtracts_basic", f"{fn_name}(3, 1)", "2"),
			("subtracts_zero", f"{fn_name}(5, 0)", "5"),
		]

	if name in {"mul", "multiply", "times"} and len(arg_types) == 2 and all(
		_is_integer_type(t) for t in arg_types
	):
		return [
			("multiplies_basic", f"{fn_name}(3, 4)", "12"),
			("multiplies_zero", f"{fn_name}(7, 0)", "0"),
		]

	return []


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
				"hax_lib::requires" in lookback or "hax_lib::ensures" in lookback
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
		child.stem for child in extraction_dir.iterdir()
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
			f'defaultTargets = ["{extraction_module}"]\n\n'
			'[[lean_lib]]\n'
			f'name = "{package_name}"\n'
			f'roots = ["{extraction_module}"]\n\n'
			'[[require]]\n'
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
_LEAN_HAX_WARMUP_PACKAGES = Path(
    os.environ.get("LEAN_HAX_WARMUP_DIR", str(Path.home() / ".cache" / "lean-hax-warmup"))
) / ".lake" / "packages"


def _ensure_lake_packages_from_warm_cache(lean_dir: Path) -> None:
	"""Copy Hax and Qq from devcontainer warm cache into lean_dir/.lake/packages.

	When the warm cache exists (from postCreateCommand lean-warmup.sh), this
	avoids lake build fetching and compiling Hax/Qq per benchmark, which
	otherwise triggers 600s tool timeouts.
	"""
	dst = lean_dir / ".lake" / "packages"
	if not _LEAN_HAX_WARMUP_PACKAGES.is_dir():
		return
	for pkg in ("Hax", "Qq"):
		src = _LEAN_HAX_WARMUP_PACKAGES / pkg
		if not src.is_dir():
			return
	dst.mkdir(parents=True, exist_ok=True)
	for pkg in ("Hax", "Qq"):
		src = _LEAN_HAX_WARMUP_PACKAGES / pkg
		tgt = dst / pkg
		if tgt.exists():
			continue
		shutil.copytree(src, tgt, symlinks=False)


class BenchmarkCopilotToolFactory(ToolFactoryInterface[Any, PipelineState]):
	"""Tool factory for Copilot SDK benchmark tools."""

	def create_tools(
		self,
		workspace: Path,
		on_output: Callable[[str], None] | None = None,
	) -> tuple[list[Any], PipelineState]:
		return create_benchmark_tools(workspace, on_output=on_output)


def create_benchmark_tools(
	workspace: Path,
	on_output: Callable[[str], None] | None = None,
) -> tuple[list[Any], PipelineState]:
	"""Return benchmark tools bound to *workspace* and the pipeline state."""
	ws = workspace.resolve()
	state = PipelineState()

	@define_tool(
		name="subagent_write_rust_tests",
		description=(
			"Run the specialist test-writing subagent. "
			"It reads src/lib.rs, writes compile-safe unit tests to tests/test_main.rs, "
			"and marks the tests prerequisite as complete for pipeline progression. "
			"Call this before cargo_test."
		),
	)
	async def subagent_write_rust_tests(params: SubagentWriteRustTestsParams) -> dict:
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
		tests_content = _generate_tests_subagent_content(ws, lib_source)
		tests_target.write_text(tests_content, encoding="utf-8")

		state.tests_subagent_ran = True
		state.on_tests_written()
		state.record("subagent_write_rust_tests", 0, tests_content, "")
		return {
			"exit_code": 0,
			"status": "ok",
			"subagent": "Rust Test Writer",
			"path": str(tests_target.relative_to(ws)),
			"generated_tests": tests_content.count("#[test]"),
		}

	@define_tool(
		name="subagent_add_hax_annotations",
		description=(
			"Run the specialist hax-annotation subagent. "
			"It annotates src/lib.rs with hax_lib contracts and writes notes to specs/hax_annotations.txt. "
			"Call this before cargo_hax_into_lean."
		),
	)
	async def subagent_add_hax_annotations(params: SubagentAddHaxAnnotationsParams) -> dict:
		lib_rs = ws / "src" / "lib.rs"
		if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
			return {
				"exit_code": -1,
				"error": (
					"BLOCKED: src/lib.rs is missing or empty. "
					"Write source code to src/lib.rs before invoking the hax subagent."
				),
			}
		if not state.tests_passed:
			return {
				"exit_code": -1,
				"error": (
					"BLOCKED: cargo_test must succeed (exit_code 0) before the hax annotation subagent. "
					"Run subagent_write_rust_tests, then cargo_test first."
				),
			}

		lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
		annotated_source, notes, inserted = _annotate_hax_subagent_content(lib_source)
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
		state.record("subagent_add_hax_annotations", 0, notes, "")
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
			"cargo", "build",
			"--manifest-path", str(ws / "Cargo.toml"),
			on_output=on_output,
		)
		state.record("cargo_build", raw["exit_code"], raw["stdout"], raw["stderr"])
		if raw["exit_code"] == 0:
			state.build_passed = True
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
		if not state.tests_subagent_ran:
			return {
				"exit_code": -1,
				"error": (
					"BLOCKED (stage 3 prerequisite): subagent_write_rust_tests must run before "
					"cargo_test. Run subagent_write_rust_tests first."
				),
			}

		tests_dir = ws / "tests"
		has_tests = False
		if tests_dir.is_dir():
			for tf in tests_dir.rglob("*.rs"):
				content = tf.read_text(encoding="utf-8", errors="replace")
				if "#[test]" in content:
					has_tests = True
					break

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
					"BLOCKED (stage 4 required): cargo_build must succeed after adding hax annotations. "
					"Run cargo_build. Do NOT go back to stage 1."
				),
			}
		if not state.tests_passed:
			return {
				"exit_code": -1,
				"error": (
					"BLOCKED (stage 3 required): cargo_test must succeed (exit_code 0) before "
					"cargo_hax_into_lean. Complete stage 3 first."
				),
			}
		if not state.hax_subagent_ran:
			return {
				"exit_code": -1,
				"error": (
					"BLOCKED (stage 4 prerequisite): subagent_add_hax_annotations must run first. "
					"Run subagent_add_hax_annotations, then cargo_build and cargo_test."
				),
			}

		lib_rs = ws / "src" / "lib.rs"
		if lib_rs.exists():
			src = lib_rs.read_text(encoding="utf-8", errors="replace")
			if "hax_lib::" not in src:
				return {
					"exit_code": -1,
					"error": (
						"BLOCKED (stage 4 required): src/lib.rs has no hax annotations. "
						"Go back to stage 4: run subagent_add_hax_annotations or add "
						"#[hax_lib::requires(...)] and #[hax_lib::ensures(...)] to functions, "
						"then cargo_build and cargo_test. Do NOT edit generated Lean files."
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
		lean_dir = _default_lake_dir(ws, params.lean_dir)
		_ensure_hax_lakefile(ws, lean_dir)
		_ensure_lake_packages_from_warm_cache(lean_dir)
		target = _detect_hax_lake_target(ws, lean_dir)
		cmd = ["lake", "build"]
		if target:
			cmd.append(target)
		raw = await _run_cmd(*cmd, cwd=lean_dir, timeout=600, on_output=on_output)
		if target and raw["exit_code"] != 0:
			combined = f"{raw.get('stdout', '')}\n{raw.get('stderr', '')}".lower()
			if "unknown target" in combined or "unknown module" in combined:
				raw = await _run_cmd(
					"lake", "build", cwd=lean_dir, timeout=600, on_output=on_output,
				)
		state.record("lake_build", raw["exit_code"], raw["stdout"], raw["stderr"])
		if raw["exit_code"] == 0:
			state.lake_passed = True
		return _format_result(raw)

	@define_tool(
		name="write_file",
		description=(
			"Write (create or overwrite) a file in the benchmark workspace. "
			"Use relative paths like 'src/lib.rs', 'tests/test_main.rs', etc. "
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
					"cargo_build, cargo_test, and cargo_hax_into_lean."
				),
			}
		# Reject smoke/trivial tests when writing to test_main.rs
		if params.path.replace("\\", "/").endswith("tests/test_main.rs"):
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
				state.on_src_written()
		elif params.path.replace("\\", "/").startswith("tests/"):
			if changed:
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
		target = _safe_resolve(ws, params.path)
		if not target.exists():
			return {"error": f"File not found: {params.path}"}
		content = target.read_text(encoding="utf-8", errors="replace")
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
			subagent_write_rust_tests,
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
