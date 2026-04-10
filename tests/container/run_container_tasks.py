#!/usr/bin/env python3
"""Run container tasks to verify that the image is set up correctly for development.

This script:
1. Verifies it is running as the `vscode` user.
2. Checks the different tools needed for the project work correctly.
3. Verifies the `vscode` user has the expected runtime permissions inside the container.
4. Reports pass/fail totals.
5. Prints stdout/stderr for failed tasks.
"""

from __future__ import annotations

import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"


@dataclass
class TaskResult:
    """Store the execution result for a single task."""

    name: str
    success: bool
    stdout: str
    stderr: str
    details: str


def _run_command(command: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run a command and capture output for task reporting."""
    return subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def _parse_requirement_package(requirement_line: str) -> str | None:
    """Extract the package name from a requirements.txt line."""
    line = requirement_line.strip()
    if not line or line.startswith("#"):
        return None

    line = line.split(";", 1)[0].split("#", 1)[0].strip()
    if not line:
        return None

    package = re.split(r"[<>=!~]", line, maxsplit=1)[0].strip()
    return package or None


def _to_import_name(package_name: str) -> str | None:
    """Map package names from requirements.txt to importable module names.

    Returns None for packages that are not importable at runtime.
    """
    if package_name.lower().startswith("types-"):
        return None

    overrides = {
        "pyyaml": "yaml",
        "github-copilot-sdk": "copilot",
        "python-dotenv": "dotenv",
    }
    if package_name.lower() in overrides:
        return overrides[package_name.lower()]

    return package_name.replace("-", "_")


def task_hax_chacha20() -> TaskResult:
    """Run cargo-hax on hax/examples/chacha20 to verify that F* extraction works."""
    task_name = "Task 1: cargo-hax chacha20 -> fstar"
    workdir = Path("/mnt/hax/examples/chacha20")
    fstar_output_dir = workdir / "proofs/fstar"
    expected_file = workdir / "proofs/fstar/extraction/Chacha20.fst"

    shutil.rmtree(fstar_output_dir, ignore_errors=True)

    result = _run_command(["cargo-hax", "into", "fstar"], cwd=workdir)
    if result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"cargo-hax failed with exit code {result.returncode}",
        )

    if not expected_file.exists():
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"Expected file not found: {expected_file}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"Verified generated file exists: {expected_file}",
    )


def task_hax_chacha20_lean() -> TaskResult:
    """Run cargo-hax on hax/examples/chacha20 to verify that Lean extraction works."""
    task_name = "Task 2: cargo-hax chacha20 -> lean"
    workdir = Path("/mnt/hax/examples/chacha20")
    lean_output_dir = workdir / "proofs/lean"
    expected_file = workdir / "proofs/lean/extraction/chacha20.lean"

    shutil.rmtree(lean_output_dir, ignore_errors=True)

    result = _run_command(["cargo-hax", "into", "lean"], cwd=workdir)
    if result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"cargo-hax failed with exit code {result.returncode}",
        )

    if not expected_file.exists():
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"Expected file not found: {expected_file}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"Verified generated file exists: {expected_file}",
    )


def _tool_version_task(task_name: str, tool_name: str, tool_command: str) -> TaskResult:
    """Run `<tool>` and report whether the tool is callable."""
    try:
        result = _run_command([tool_name, tool_command], cwd=PROJECT_ROOT)
    except FileNotFoundError as exc:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr=str(exc),
            details=f"{tool_name} command not found",
        )

    if result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"{tool_name} failed with exit code {result.returncode}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"{tool_name} succeeded",
    )


def task_lean_command() -> TaskResult:
    """Verify Lean exists and runs via `lean --version`."""
    return _tool_version_task("Task 3: lean --version", "lean", "--version")


def task_lake_command() -> TaskResult:
    """Verify Lake exists and runs via `lake --version`."""
    return _tool_version_task("Task 4: lake --version", "lake", "--version")


def task_fstar_command() -> TaskResult:
    """Verify F* exists and runs via `fstar --version`."""
    return _tool_version_task("Task 5: fstar --version", "fstar", "--version")

def test_charon_command() -> TaskResult:
    """Verify Charon exists and runs via `charon version`."""
    return _tool_version_task("Task 6: charon version", "charon", "version")

def test_aeneas_command() -> TaskResult:
    """Verify Aeneas exists and runs via `aeneas -version`."""
    return _tool_version_task("Task 7: aeneas -version", "aeneas", "-version")


def task_import_requirements() -> TaskResult:
    """Create and run a Python script containing all imports in requirements.txt."""
    task_name = "Task 8: import all requirements and run"

    if not REQUIREMENTS_FILE.exists():
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr="",
            details=f"requirements.txt not found at {REQUIREMENTS_FILE}",
        )

    package_names: list[str] = []
    for line in REQUIREMENTS_FILE.read_text(encoding="utf-8").splitlines():
        package = _parse_requirement_package(line)
        if package:
            package_names.append(package)

    imports = [name for pkg in package_names if (name := _to_import_name(pkg)) is not None]

    generated_lines = [
        '"""Generated import smoke test for requirements.txt packages."""',
        "",
    ]
    generated_lines.extend([f"import {name}" for name in imports])
    generated_lines.extend(["", 'print("Hello, World")', ""])

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix="_requirements_import_check.py",
        dir="/tmp",
        delete=False,
    ) as generated_file:
        generated_file.write("\n".join(generated_lines))
        generated_path = Path(generated_file.name)

    try:
        result = _run_command([sys.executable, str(generated_path)], cwd=PROJECT_ROOT)
    finally:
        generated_path.unlink(missing_ok=True)

    if result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=result.stdout,
            stderr=result.stderr,
            details=f"Generated file failed with exit code {result.returncode}: {generated_path}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"Successfully ran generated file: {generated_path}",
    )


def _probe_directory_write(path: Path) -> tuple[bool, str]:
    """Verify that the current user can create and remove a file in the given directory."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return False, f"failed to create directory '{path}': {exc}"

    probe_file = path / ".container_write_probe"
    try:
        probe_file.write_text("probe\n", encoding="utf-8")
        probe_file.unlink()
    except OSError as exc:
        return False, f"failed to create/delete probe file in '{path}': {exc}"

    return True, ""


def task_vscode_runtime_permissions() -> TaskResult:
    """Verify that the vscode user has expected writable locations inside the container."""
    task_name = "Task 9: vscode runtime permissions"

    home_dir = Path.home()
    home_env = os.environ.get("HOME", "")
    cache_dir = home_dir / ".cache" / "rust-verification"
    local_state_dir = home_dir / ".local" / "share" / "rust-verification"
    tmp_dir = Path("/tmp")

    failures: list[str] = []

    if home_env and Path(home_env) != home_dir:
        failures.append(f"HOME env '{home_env}' does not match resolved home '{home_dir}'")

    for directory in [home_dir, tmp_dir, cache_dir, local_state_dir]:
        if directory in (cache_dir, local_state_dir):
            parent = directory.parent
            if parent.exists() and not os.access(parent, os.R_OK | os.W_OK | os.X_OK):
                failures.append(f"parent directory is not accessible: {parent}")
                continue

        if directory.exists() and not directory.is_dir():
            failures.append(f"path exists but is not a directory: {directory}")
            continue

        ok, error = _probe_directory_write(directory)
        if not ok:
            failures.append(error)

    if failures:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr="\n".join(failures),
            details="The vscode user does not have expected runtime permissions inside the container",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout="",
        stderr="",
        details=(
            "Verified writable runtime locations for vscode user: "
            f"{home_dir}, {tmp_dir}, {cache_dir}, {local_state_dir}"
        ),
    )


def _require_vscode_user() -> tuple[bool, str]:
    """Check that the current user is the expected container user."""
    current_user = getpass.getuser()
    if current_user != "vscode":
        return False, f"This script must run as 'vscode'. Current user: '{current_user}'"
    return True, "User check passed (running as 'vscode')."


def _print_result(result: TaskResult) -> None:
    """Print a formatted task result."""
    status = "PASS" if result.success else "FAIL"
    print(f"[{status}] {result.name}: {result.details}")
    if not result.success:
        print("--- stdout ---")
        print(result.stdout.rstrip() or "<empty>")
        print("--- stderr ---")
        print(result.stderr.rstrip() or "<empty>")


def main() -> int:
    """Run all container tasks and return process exit code."""
    ok, message = _require_vscode_user()
    if not ok:
        print(f"[FAIL] User check: {message}")
        return 1

    print(f"[PASS] User check: {message}")

    tasks: list[Callable[[], TaskResult]] = [
        task_hax_chacha20,
        task_hax_chacha20_lean,
        task_lean_command,
        task_lake_command,
        task_fstar_command,
        test_charon_command,
        test_aeneas_command,
        task_import_requirements,
        task_vscode_runtime_permissions,
    ]

    results = [task() for task in tasks]
    for result in results:
        _print_result(result)

    passed = sum(1 for result in results if result.success)
    failed = len(results) - passed
    print(f"\nSummary: {passed} succeeded, {failed} failed, {len(results)} total")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
