from __future__ import annotations

import asyncio
import os
import shlex
import time
from typing import Any

from pydantic import BaseModel, Field

from src.benchmark.aeneas_util import write_aeneas_lake_manifest
from src.models.tooldefs.helpers import (
    _LEAN_LAKE_ARTIFACT_CACHE_DIR,
    _LEAN_SHARED_BUILD_CACHE_ROOT,
    default_lake_dir,
    detect_hax_lake_target,
    ensure_lake_packages_from_warm_cache,
    ensure_lakefile_artifact_cache_enabled,
    lake_project_requires_aeneas,
    lake_project_requires_hax,
    lean_package_name,
    run_cmd,
    seed_root_build_from_shared_cache,
    shared_root_build_cache_key,
    store_root_build_in_shared_cache,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime
from src.models.tooldefs.helpers import format_result


class LakeBuildParams(BaseModel):
    """Parameters for lake build tool."""

    path: str = Field(
        default="proofs",
        description="Sub-directory (relative to workspace) containing the Lake project",
    )


async def lake_build(runtime: ToolRuntime, params: LakeBuildParams) -> dict[str, Any]:
    lake_t0 = time.monotonic()
    if runtime.metrics is not None:
        runtime.metrics.lean_attempts += 1
    lean_dir = default_lake_dir(runtime.ws, params.path)
    log_path = runtime.ws / "results" / "lake-build.log"
    debug_path = runtime.ws / "results" / "lake-build-debug.log"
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
    if lake_project_requires_aeneas(lean_dir):
        await asyncio.to_thread(write_aeneas_lake_manifest, lean_package_name(runtime.ws), lean_dir)
        _debug("lake_build: refreshed Aeneas lake-manifest.json")
    hax_lake_project = lake_project_requires_hax(lean_dir)
    cache_elapsed = 0.0
    artifact_cache_config_state = "skipped"
    cache_status: dict[str, Any] = {
        "warm_cache_available": False,
        "package_modes": {"Hax": "skipped", "Qq": "skipped"},
        "manifest_state": "skipped",
        "toolchain_state": "skipped",
        "artifact_cache_dir": str(_LEAN_LAKE_ARTIFACT_CACHE_DIR),
    }
    # Populate .lake/packages and lake-manifest from the Hax warm cache only for
    # Hax-generated Lake projects. Aeneas projects carry a path dependency named
    # "aeneas"; copying the Hax manifest here makes Lake reject the project.
    if hax_lake_project:
        if runtime.on_output:
            runtime.on_output("Preparing Lean cache (linking Hax/Qq)...")
        await asyncio.sleep(0)  # Yield so TUI can refresh
        cache_t0 = time.monotonic()
        cache_status = await asyncio.to_thread(
            ensure_lake_packages_from_warm_cache, lean_dir, lean_package_name(runtime.ws)
        )
        cache_elapsed = time.monotonic() - cache_t0
        artifact_cache_config_state = await asyncio.to_thread(
            ensure_lakefile_artifact_cache_enabled, lean_dir
        )
    toolchain_text = (
        (lean_dir / "lean-toolchain").read_text(encoding="utf-8").strip()
        if (lean_dir / "lean-toolchain").is_file()
        else "missing"
    )
    _debug(
        f"lake_build: hax_lake_project={hax_lake_project} "
        "warm cache applied "
        f"in {cache_elapsed:.3f}s "
        f"Hax={cache_status['package_modes']['Hax']} "
        f"Qq={cache_status['package_modes']['Qq']} "
        f"manifest={cache_status['manifest_state']} "
        f"toolchain={cache_status['toolchain_state']} "
        f"artifact_cache_config={artifact_cache_config_state}"
    )
    _debug(f"lake_build: lean_toolchain={toolchain_text}")
    _debug(f"lake_build: artifact_cache_dir={cache_status['artifact_cache_dir']}")
    if runtime.on_output:
        message = (
            "Cache ready.\n\nRunning lake build..." if hax_lake_project else "Running lake build..."
        )
        runtime.on_output(message)
    # CRITICAL: Redirect ALL lake output to file. Never pipe to Python/terminal.
    # Output can crash VS Code terminal (escape sequences, binary, etc). Using
    # output_to_file + exec redirect ensures nothing reaches our process.
    # If we can detect a concrete Hax-generated Lean target (e.g. `extraction.<crate>`),
    # pass it to `lake build <target>`. Otherwise, fall back to `lake build`
    # without an explicit target.
    target = detect_hax_lake_target(runtime.ws, lean_dir)
    shared_cache_key = shared_root_build_cache_key(lean_dir, target) if target else ""
    shared_cache_dir = _LEAN_SHARED_BUILD_CACHE_ROOT / shared_cache_key if target else None
    shared_cache_hit = False
    if target and shared_cache_dir is not None:
        shared_cache_hit = await asyncio.to_thread(
            seed_root_build_from_shared_cache, shared_cache_dir, lean_dir, target
        )
        _debug(f"lake_build: shared_root_cache key={shared_cache_key} hit={shared_cache_hit}")
        if shared_cache_hit and runtime.on_output:
            runtime.on_output("Seeded root Lean artifacts from shared cache...")
    build_args = " ".join(t for t in [target] if t)
    log_abs = str(log_path.resolve())
    mappings_abs = str((runtime.ws / "results" / "lake-root-mappings.jsonl").resolve())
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
    raw = await run_cmd(
        *cmd,
        cwd=lean_dir,
        timeout=600,
        output_to_file=log_path,
        on_output=runtime.on_output,
        env=lake_env,
    )

    for line in raw["stdout"].splitlines():
        if "declaration uses `sorry`" in line:
            _debug("lake_build: detected sorry declaration.")
            package_name = lean_package_name(runtime.ws)
            sorry_warning = line.split("warning: declaration uses `sorry`")[0].strip()
            file_path_only_diretory = sorry_warning[1].split(":")[0] if len(sorry_warning) > 1 else ""
            if file_path_only_diretory.startswith(package_name + "/") or file_path_only_diretory.endswith(".lean") and "/" not in file_path_only_diretory:
                _debug("lake_build: detected sorry in user project.")
                raw["exit_code"] = 1

    build_elapsed = time.monotonic() - build_t0
    _debug("lake_build: process exited")
    if target and raw["exit_code"] != 0:
        combined = f"{raw.get('stdout', '')}\n{raw.get('stderr', '')}".lower()
        if "unknown target" in combined or "unknown module" in combined:
            _debug("lake_build: retry without target")
            shell_cmd_fallback = (
                f'exec 1>"{log_abs}" 2>&1; ' f"exec lake build -o {shlex.quote(mappings_abs)}"
            )
            raw = await run_cmd(
                "bash",
                "-c",
                shell_cmd_fallback,
                cwd=lean_dir,
                timeout=600,
                output_to_file=log_path,
                on_output=runtime.on_output,
                env=lake_env,
            )

    raw["stdout"]

    if target and shared_cache_dir is not None and raw["exit_code"] == 0:
        stored = await asyncio.to_thread(
            store_root_build_in_shared_cache, shared_cache_dir, lean_dir, target
        )
        _debug(f"lake_build: shared_root_cache stored={stored} key={shared_cache_key}")
    _debug(f"lake_build: build_elapsed_s={build_elapsed:.3f}")
    _debug(f"lake_build: total_elapsed_s={time.monotonic() - total_t0:.3f}")
    _debug(f"lake_build: done exit_code={raw['exit_code']}")
    # Output already streamed live via _run_cmd tail; no need to mirror again
    lake_dt = time.monotonic() - lake_t0
    if runtime.metrics is not None:
        runtime.metrics.add_lake_build_time(lake_dt)
        runtime.metrics.note_lake_build_outcome(raw["exit_code"], runtime.ws)
    outcome = runtime.record(
        "lake_build",
        raw["exit_code"],
        raw["stdout"],
        raw["stderr"],
        duration_seconds=lake_dt,
    )
    raw["pipeline"] = outcome.to_dict()
    return format_result(raw)


def lake_build_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: LakeBuildParams) -> dict[str, Any]:
        return await lake_build(runtime, params)

    return ToolDef(
        name="lake_build",
        description=(
            "Run `lake build` in the Lean project directory to verify proofs. "
            "PREREQUISITE: the workspace must already contain a valid Lean project, "
            "for example from `cargo_hax_into_lean` or an Aeneas proofs directory "
            "under `proofs/`. On failure returns exit_code, stdout, and stderr "
            "with Lean type-checking or proof errors."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=LakeBuildParams,
    )
