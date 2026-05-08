from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.workspace import _REPO_ROOT
from src.models.tooldefs import helpers as tool_helpers
from src.models.tooldefs.helpers import lean_lsp_invalidation_path, run_cmd


def _emit(on_output: Callable[[str], None], message: str) -> None:
    try:
        on_output(message)
    except Exception:
        return


async def run_hax_prewarm(on_output: Callable[[str], None]) -> None:
    """Run the Hax Lean package warmup command in the background."""
    package_cache = tool_helpers.LEAN_HAX_WARMUP_PACKAGES
    cache_state = "available" if package_cache.is_dir() else "not found"
    _emit(on_output, f"Hax mode: Lean warm package cache {cache_state} at {package_cache}.")

    warmup_script = _REPO_ROOT / ".devcontainer" / "scripts" / "lean-warmup.sh"
    if not warmup_script.is_file():
        _emit(on_output, f"Hax mode: warmup script not found at {warmup_script}; skipping.")
        return

    _emit(on_output, f"Hax mode: running package prewarm command: bash {warmup_script}")
    output = await run_cmd(
        "bash",
        str(warmup_script),
        cwd=_REPO_ROOT,
        on_output=on_output,
        timeout=600,
    )
    if output["exit_code"] == 0:
        _emit(on_output, "Hax mode: package prewarm complete.")
        return
    stderr = str(output.get("stderr") or "").strip()
    stdout = str(output.get("stdout") or "").strip()
    detail = stderr or stdout or "no output captured"
    _emit(
        on_output,
        f"Hax mode: package prewarm failed with exit code {output['exit_code']}: {detail}",
    )


async def run_aeneas_prewarm(workspace: Path, on_output: Callable[[str], None]) -> None:
    """Run Charon/Aeneas extraction and initial Lake build in the background."""
    _emit(on_output, "Aeneas mode: running Charon/Aeneas extraction in the background.")
    init_output = await aeneas_init(workspace, on_output)
    if init_output.get("exit_code") != 0:
        _emit(
            on_output,
            "Aeneas mode: Charon/Aeneas extraction finished with "
            f"exit code {init_output.get('exit_code')}.",
        )
        return

    _touch_lean_lsp_invalidation(workspace, "aeneas-init")
    _emit(on_output, "Aeneas mode: running initial lake build in the background.")
    output = await run_cmd(
        "lake",
        "build",
        cwd=workspace / "proofs",
        on_output=on_output,
        timeout=600,
    )
    if output["exit_code"] == 0:
        _touch_lean_lsp_invalidation(workspace, "aeneas-lake-build")
        _emit(on_output, "Aeneas mode: workspace prewarm complete.")
        return

    stderr = str(output.get("stderr") or "").strip()
    stdout = str(output.get("stdout") or "").strip()
    detail = stderr or stdout or "no output captured"
    _emit(
        on_output,
        "Aeneas mode: initial lake build failed during background prewarm "
        f"with exit code {output['exit_code']}: {detail}",
    )


def _touch_lean_lsp_invalidation(workspace: Path, reason: str) -> None:
    marker = lean_lsp_invalidation_path(workspace / "proofs")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(f"{time.time_ns()} {reason}\n", encoding="utf-8")
