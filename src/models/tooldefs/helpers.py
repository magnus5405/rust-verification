"""Helper functions for agent tool definitions"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any, Awaitable, Callable, Dict

LEAN_LSP_INVALIDATION_FILE = ".rust-verification-lean-lsp-invalidated"
_LAKEFILE_NAMES = ("lakefile.lean", "lakefile.toml")
_LEAN_PROJECT_CONTROL_FILES = {
    "lake-manifest.json",
    "lakefile.lean",
    "lakefile.toml",
    "lean-toolchain",
}

_LEAN_SHARED_BUILD_CACHE_ROOT = Path(
    os.environ.get(
        "LEAN_BENCHMARK_BUILD_CACHE_DIR",
        str(Path.home() / ".cache" / "lean-benchmark-builds"),
    )
)


def normalize_lean_project_path(project_path: str | Path) -> Path:
    """Return a canonical Lean project root or raise a clear workspace error."""
    candidate = Path(project_path).expanduser()
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"Lean workspace '{project_path}' does not exist.") from exc
    except OSError as exc:
        raise ValueError(f"Lean workspace '{project_path}' cannot be resolved: {exc}") from exc

    if not resolved.is_dir():
        raise ValueError(f"Lean workspace '{resolved}' is not a directory.")
    if not (resolved / "lean-toolchain").is_file():
        raise ValueError(f"Lean workspace '{resolved}' is missing lean-toolchain.")
    if not any((resolved / name).is_file() for name in _LAKEFILE_NAMES):
        raise ValueError(f"Lean workspace '{resolved}' is missing lakefile.lean or lakefile.toml.")
    return resolved


def lean_lsp_invalidation_path(lean_project_path: str | Path) -> Path:
    """Return the marker path watched by the Lean LSP MCP shim."""
    marker_name = os.environ.get("LEAN_LSP_MCP_INVALIDATION_FILE", LEAN_LSP_INVALIDATION_FILE)
    return Path(lean_project_path) / marker_name


def path_should_invalidate_lean_lsp(workspace: Path, target: Path) -> bool:
    """Return True when a write can change Lean LSP project state."""
    ws = workspace.resolve(strict=False)
    resolved = target.resolve(strict=False)
    try:
        relative = resolved.relative_to(ws)
    except ValueError:
        return False

    if not relative.parts or relative.parts[0] != "proofs":
        return False
    if relative.name in _LEAN_PROJECT_CONTROL_FILES:
        return True
    return resolved.suffix == ".lean"


def bump_lean_lsp_invalidation(workspace: Path, target: Path) -> Path | None:
    """Bump the marker consumed by the Lean LSP MCP shim after Lean writes."""
    if not path_should_invalidate_lean_lsp(workspace, target):
        return None

    marker = lean_lsp_invalidation_path(workspace / "proofs")
    marker.parent.mkdir(parents=True, exist_ok=True)
    reason = target.resolve(strict=False).relative_to(workspace.resolve(strict=False))
    marker.write_text(f"{time.time_ns()} {reason.as_posix()}\n", encoding="utf-8")
    return marker


def install_lean_lsp_mcp_safety_hooks(logger: Callable[[str], None] | None = None) -> None:
    """Patch lean-lsp-mcp to normalize paths and honor write invalidations."""
    import lean_lsp_mcp.client_utils as client_utils
    from mcp.server.fastmcp import Context
    import lean_lsp_mcp.server as server

    if getattr(server, "_rust_verification_safety_hooks_installed", False):
        return

    original_setup_client_for_file = server.setup_client_for_file
    original_resolve_file_path = server.resolve_file_path
    original_infer_project_path = server.infer_project_path

    def _log(message: str) -> None:
        if logger is not None:
            logger(message)

    def _marker_token(project_root: Path) -> str:
        marker = lean_lsp_invalidation_path(project_root)
        try:
            return marker.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return ""
        except OSError as exc:
            _log(f"Lean LSP invalidation marker could not be read: {exc}")
            return ""

    def _invalidate_if_needed(ctx: Context[Any, Any]) -> None:
        lifespan = ctx.request_context.lifespan_context
        project_root = getattr(lifespan, "lean_project_path", None)
        if project_root is None:
            return
        project_root = Path(project_root).resolve(strict=False)
        token = _marker_token(project_root)
        previous_token = getattr(lifespan, "_rust_verification_lsp_token", None)
        if token == previous_token:
            return

        setattr(lifespan, "_rust_verification_lsp_token", token)
        if previous_token is None:
            return

        with client_utils.CLIENT_LOCK:
            previous_client = client_utils.replace_shared_client(project_root, None)
            if getattr(lifespan, "client", None) is previous_client:
                lifespan.client = None

        if previous_client is not None:
            try:
                previous_client.close()
            except Exception as exc:
                _log(f"Lean LSP client close failed during invalidation: {exc}")
        _log(f"Lean LSP client invalidated for {project_root}")

    def _normalized_path(ctx: Context[Any, Any], file_path: str, *, require_exists: bool) -> str:
        lifespan = ctx.request_context.lifespan_context
        project_root = getattr(lifespan, "lean_project_path", None)
        if project_root is None:
            return file_path

        path_obj = Path(file_path).expanduser()
        candidate = path_obj if path_obj.is_absolute() else Path(project_root) / path_obj
        try:
            return str(candidate.resolve(strict=require_exists))
        except (FileNotFoundError, OSError):
            return file_path

    def setup_client_for_file(ctx: Context[Any, Any], file_path: str) -> str | None:
        _invalidate_if_needed(ctx)
        normalized = _normalized_path(ctx, file_path, require_exists=True)
        result: str | None = original_setup_client_for_file(ctx, normalized)
        return result

    def resolve_file_path(
        ctx: Context[Any, Any],
        file_path: str,
        *,
        require_exists: bool = True,
    ) -> Path:
        normalized = _normalized_path(ctx, file_path, require_exists=require_exists)
        result: Path = original_resolve_file_path(ctx, normalized, require_exists=require_exists)
        return result

    def infer_project_path(file_path: str, ctx: Context[Any, Any] | None = None) -> Path | None:
        if ctx is None:
            result: Path | None = original_infer_project_path(file_path, ctx=ctx)
            return result
        normalized = _normalized_path(ctx, file_path, require_exists=False)
        result = original_infer_project_path(normalized, ctx=ctx)
        return result

    server.setup_client_for_file = setup_client_for_file
    server.resolve_file_path = resolve_file_path
    server.infer_project_path = infer_project_path
    server._rust_verification_safety_hooks_installed = True


# ---------------------------------------------------------------------------
# Subprocess helper
# ---------------------------------------------------------------------------


async def run_cmd(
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

    def with_dur(d: Dict[str, Any]) -> Dict[str, Any]:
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
        return with_dur(
            {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command not found: {exc}",
            }
        )

    if output_to_file is not None:

        async def tail_log_and_wait() -> str:
            """Wait for proc, tailing log file to on_output so TUI shows progress."""
            waiter = asyncio.create_task(proc.wait())
            last_pos = 0
            stream_cb = on_output
            while not waiter.done():
                await asyncio.sleep(1.5)
                if stream_cb and output_to_file.exists():
                    try:
                        with open(output_to_file, "r", encoding="utf-8", errors="replace") as f:
                            f.seek(last_pos)
                            new_content = f.read()
                            last_pos = f.tell()
                        if new_content:
                            for line in new_content.splitlines():
                                try:
                                    stream_cb(line)
                                except Exception:
                                    pass
                    except (OSError, UnicodeDecodeError):
                        pass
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
            stdout_str = await asyncio.wait_for(tail_log_and_wait(), timeout=timeout)
        except asyncio.CancelledError:
            proc.kill()
            await proc.wait()
            raise
        except asyncio.TimeoutError:
            proc.kill()
            return with_dur(
                {
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s",
                }
            )
        return with_dur(
            {
                "exit_code": -1 if proc.returncode is None else proc.returncode,
                "stdout": stdout_str,
                "stderr": "",
            }
        )

    if on_output is None:
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.CancelledError:
            proc.kill()
            await proc.wait()
            raise
        except asyncio.TimeoutError:
            proc.kill()
            return with_dur(
                {
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s",
                }
            )
        return with_dur(
            {
                "exit_code": proc.returncode,
                "stdout": stdout_bytes.decode("utf-8", errors="replace"),
                "stderr": stderr_bytes.decode("utf-8", errors="replace"),
            }
        )

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []

    async def read_stream(stream: asyncio.StreamReader, acc: list[str]) -> None:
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
                read_stream(proc.stdout, stdout_parts),  # type: ignore[arg-type]
                read_stream(proc.stderr, stderr_parts),  # type: ignore[arg-type]
            ),
            timeout=timeout,
        )
        await proc.wait()
    except asyncio.CancelledError:
        proc.kill()
        await proc.wait()
        raise
    except asyncio.TimeoutError:
        proc.kill()
        return with_dur(
            {
                "exit_code": -1,
                "stdout": "".join(stdout_parts),
                "stderr": f"Command timed out after {timeout}s",
            }
        )

    return with_dur(
        {
            "exit_code": proc.returncode,
            "stdout": "".join(stdout_parts),
            "stderr": "".join(stderr_parts),
        }
    )


def format_result(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Format tool result based on exit code."""
    if raw["exit_code"] == 0:
        result: Dict[str, Any] = {"exit_code": 0, "stdout": raw.get("stdout", "")}
        if raw.get("pipeline", {}).get("message"):
            result["pipeline"] = raw["pipeline"]
        return result
    if not raw.get("pipeline", {}).get("message"):
        raw.pop("pipeline", None)
    return raw


def add_pipeline_notification(result: Dict[str, Any], outcome: Any) -> Dict[str, Any]:
    """Attach pipeline transition info only when it has a user-visible message."""
    pipeline = outcome.to_dict()
    if pipeline.get("message"):
        result["pipeline"] = pipeline
    return result


# ---------------------------------------------------------------------------
# Path-safety helper
# ---------------------------------------------------------------------------


def safe_resolve(workspace: Path, relative: str) -> Path:
    """Resolve *relative* inside *workspace*, raising on traversal."""
    resolved = (workspace / relative).resolve(strict=False)
    ws_resolved = workspace.resolve(strict=True)
    try:
        resolved.relative_to(ws_resolved)
    except ValueError:
        raise ValueError(f"Path escapes workspace: {relative}")
    return resolved


def lean_package_name(workspace: Path) -> str:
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


def cargo_crate_name(workspace: Path) -> str:
    """Return Cargo crate import name for Rust tests."""
    return lean_package_name(workspace)


def rust_tests_bypass_library_coverage(tests_src: str) -> bool:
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


_HAX_ANNOTATION_FN_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?"
    r"(?:unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?fn\s+",
)


SpecialistRunner = Callable[[str, str], Awaitable[Dict[str, Any]]]


def annotate_hax_subagent_content(lib_source: str) -> tuple[str, str, int]:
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


def is_generated_lean_path(relative_path: str) -> bool:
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


def default_lake_dir(workspace: Path, requested_dir: str) -> Path:
    """Prefer Hax Lean output directory when the default proofs path is requested."""
    if requested_dir == "proofs":
        hax_dir = safe_resolve(workspace, "proofs/lean")
        if hax_dir.is_dir():
            return hax_dir
    return safe_resolve(workspace, requested_dir)


def detect_hax_lake_target(workspace: Path, lean_dir: Path) -> str | None:
    """Resolve a concrete Lake target for Hax extraction output, when present."""
    extraction_dir = lean_dir / "extraction"
    if not extraction_dir.is_dir():
        return None

    crate_name = lean_package_name(workspace)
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


def ensure_hax_lakefile(workspace: Path, lean_dir: Path) -> bool:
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

    package_name = lean_package_name(workspace)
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
LEAN_HAX_WARMUP_ROOT: Path = Path(
    os.environ.get("LEAN_HAX_WARMUP_DIR", str(Path.home() / ".cache" / "lean-hax-warmup"))
)
LEAN_HAX_WARMUP_PACKAGES: Path = LEAN_HAX_WARMUP_ROOT / ".lake" / "packages"
_LEAN_LAKE_ARTIFACT_CACHE_DIR = Path(
    os.environ.get("LEAN_LAKE_CACHE_DIR", str(Path.home() / ".cache" / "lean-lake-artifacts"))
)


def write_text_if_changed(path: Path, content: str) -> bool:
    """Write *content* only when it differs from the existing file."""
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    if existing == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def ensure_lakefile_artifact_cache_enabled(lean_dir: Path) -> str:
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
    return "written" if write_text_if_changed(lakefile_toml, updated) else "unchanged"


def lake_project_requires_hax(lean_dir: Path) -> bool:
    """Return True when a Lake project declares the Hax Lean dependency."""
    lakefile_toml = lean_dir / "lakefile.toml"
    if not lakefile_toml.is_file():
        return False
    try:
        content = lakefile_toml.read_text(encoding="utf-8")
    except OSError:
        return False
    return (
        'name = "Hax"' in content
        or 'git.url = "https://github.com/cryspen/hax"' in content
        or 'git.url = "https://github.com/hacspec/hax"' in content
    )


def lake_project_requires_aeneas(lean_dir: Path) -> bool:
    """Return True when a Lake project declares the Aeneas Lean dependency."""
    lakefile_lean = lean_dir / "lakefile.lean"
    if not lakefile_lean.is_file():
        return False
    try:
        content = lakefile_lean.read_text(encoding="utf-8")
    except OSError:
        return False
    return "require aeneas" in content


def copy_file_if_changed(src: Path, dst: Path) -> bool:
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


def hax_revision_from_manifest(manifest_path: Path) -> str:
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


def target_artifact_relative_paths(target: str) -> list[Path]:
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


def shared_root_build_cache_key(lean_dir: Path, target: str) -> str:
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
    hash_input.update(hax_revision_from_manifest(lean_dir / "lake-manifest.json").encode("utf-8"))
    return hash_input.hexdigest()[:24]


def seed_root_build_from_shared_cache(cache_dir: Path, lean_dir: Path, target: str) -> bool:
    """Populate benchmark-local root build artifacts from a shared cache entry."""
    artifact_paths = target_artifact_relative_paths(target)
    if not artifact_paths:
        return False
    if not all((cache_dir / artifact_path).is_file() for artifact_path in artifact_paths):
        return False
    for artifact_path in artifact_paths:
        dst = lean_dir / artifact_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache_dir / artifact_path, dst)
    return True


def store_root_build_in_shared_cache(cache_dir: Path, lean_dir: Path, target: str) -> bool:
    """Persist benchmark-local root build artifacts into the shared cache."""
    artifact_paths = target_artifact_relative_paths(target)
    if not all((lean_dir / artifact_path).is_file() for artifact_path in artifact_paths):
        return False
    for artifact_path in artifact_paths:
        src = lean_dir / artifact_path
        dst = cache_dir / artifact_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return True


def ensure_lake_packages_from_warm_cache(lean_dir: Path, package_name: str) -> Dict[str, Any]:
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
    if not LEAN_HAX_WARMUP_PACKAGES.is_dir():
        return status
    status["warm_cache_available"] = True
    for pkg in ("Hax", "Qq"):
        src = LEAN_HAX_WARMUP_PACKAGES / pkg
        if not src.is_dir():
            return status

    dst_packages = lean_dir / ".lake" / "packages"
    dst_packages.mkdir(parents=True, exist_ok=True)
    for pkg in ("Hax", "Qq"):
        src = LEAN_HAX_WARMUP_PACKAGES / pkg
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
    manifest_src = LEAN_HAX_WARMUP_ROOT / "lake-manifest.json"
    manifest_dst = lean_dir / "lake-manifest.json"
    if manifest_src.is_file():
        try:
            manifest = json.loads(manifest_src.read_text(encoding="utf-8"))
            manifest["name"] = package_name
            status["manifest_state"] = (
                "written"
                if write_text_if_changed(
                    manifest_dst, json.dumps(manifest, indent=1, sort_keys=False)
                )
                else "unchanged"
            )
        except (OSError, json.JSONDecodeError, KeyError):
            status["manifest_state"] = "error"

    # Copy lean-toolchain so Lake uses the same Lean version as the pre-built .olean files.
    # .olean files are version-specific; a mismatch (e.g. benchmark v4.28 vs warm v4.29) forces full rebuild.
    toolchain_src = LEAN_HAX_WARMUP_ROOT / "lean-toolchain"
    toolchain_dst = lean_dir / "lean-toolchain"
    if toolchain_src.is_file():
        try:
            status["toolchain_state"] = (
                "written" if copy_file_if_changed(toolchain_src, toolchain_dst) else "unchanged"
            )
        except OSError:
            status["toolchain_state"] = "error"
    return status
