#!/usr/bin/env python3
"""Run devcontainer tasks to verify that the environment is set up correctly for development.

This script:
1. Verifies it is running as the `vscode` user.
2. Checks the different tools needed for the project work correctly (e.g. cargo-hax, Python imports).
3. Verifies workspace ownership and Git write/restore behavior.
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
import uuid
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

    # Drop environment markers and inline comments.
    line = line.split(";", 1)[0].split("#", 1)[0].strip()
    if not line:
        return None

    # Keep only package name before version specifiers.
    package = re.split(r"[<>=!~]", line, maxsplit=1)[0].strip()
    return package or None


def _to_import_name(package_name: str) -> str | None:
    """Map package names from requirements.txt to importable module names.

    Returns None for packages that are not importable at runtime (e.g. type stubs).
    """
    # Type stub packages (types-*) install .pyi files for static analysis only;
    # they do not provide importable runtime modules.
    if package_name.lower().startswith("types-"):
        return None

    overrides = {
        "pyyaml": "yaml",
        "github-copilot-sdk": "copilot",
        "python-dotenv": "dotenv",
    }
    if package_name.lower() in overrides:
        return overrides[package_name.lower()]

    # Most package names are importable after replacing dashes with underscores.
    return package_name.replace("-", "_")


def _git_tracked_files() -> tuple[list[Path], str]:
    """Return all tracked files in the repository."""
    result = _run_command(["git", "ls-files", "-z"], cwd=PROJECT_ROOT)
    if result.returncode != 0:
        return [], result.stderr or result.stdout

    files = [PROJECT_ROOT / rel for rel in result.stdout.split("\0") if rel]
    return files, ""


def _git_relative_path(path: Path) -> str:
    """Return a git-compatible relative POSIX path."""
    return path.relative_to(PROJECT_ROOT).as_posix()


def _git_file_is_clean(path: Path) -> tuple[bool, str]:
    """Return whether a tracked file currently has no local modifications."""
    result = _run_command(
        ["git", "status", "--porcelain", "--", _git_relative_path(path)],
        cwd=PROJECT_ROOT,
    )
    if result.returncode != 0:
        return False, result.stderr or result.stdout

    return result.stdout.strip() == "", ""


def task_hax_chacha20() -> TaskResult:
    """Run cargo-hax in on the hax/examples/chacha20 to verify that hax can correctly generate a F* proof."""
    task_name = "Task 1: cargo-hax chacha20 -> fstar"
    workdir = Path("/mnt/hax/examples/chacha20")
    fstar_output_dir = workdir / "proofs/fstar"
    expected_file = workdir / "proofs/fstar/extraction/Chacha20.fst"

    # Ensure output is generated from a clean state for this test run.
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

    # Ensure output is generated from a clean state for this test run.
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


def _tool_version_task(task_name: str, tool_name: str) -> TaskResult:
    """Run `<tool> --version` and report whether the tool is callable."""
    try:
        result = _run_command([tool_name, "--version"], cwd=PROJECT_ROOT)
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
            details=f"{tool_name} --version failed with exit code {result.returncode}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"{tool_name} --version succeeded",
    )


def task_lean_command() -> TaskResult:
    """Verify Lean exists and runs via `lean --version`."""
    return _tool_version_task("Task 3: lean --version", "lean")


def task_lake_command() -> TaskResult:
    """Verify Lake exists and runs via `lake --version`."""
    return _tool_version_task("Task 4: lake --version", "lake")


def task_fstar_command() -> TaskResult:
    """Verify F* exists and runs via `fstar --version`."""
    return _tool_version_task("Task 5: fstar --version", "fstar")


def task_import_requirements() -> TaskResult:
    """Create and run a Python script containing all imports in requirements.txt."""
    task_name = "Task 6: import all requirements and run"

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
            details=(
                f"Generated file failed with exit code {result.returncode}: " f"{generated_path}"
            ),
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=result.stdout,
        stderr=result.stderr,
        details=f"Successfully ran generated file: {generated_path}",
    )


def task_workspace_ownership() -> TaskResult:
    """Verify tracked files and their parent directories are owned by and writable for the current user."""
    task_name = "Task 7: workspace ownership and write access"
    tracked_files, git_error = _git_tracked_files()
    if git_error:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr=git_error,
            details="Unable to enumerate tracked files with git ls-files",
        )

    if not tracked_files:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr="",
            details="No tracked files found in repository",
        )

    current_uid = os.getuid()
    current_gid = os.getgid()

    paths_to_check: list[Path] = [PROJECT_ROOT, PROJECT_ROOT / ".git"]
    seen: set[Path] = set(paths_to_check)

    for tracked_file in tracked_files:
        for path in (tracked_file.parent, tracked_file):
            if path not in seen:
                paths_to_check.append(path)
                seen.add(path)

    mismatches: list[str] = []

    for path in paths_to_check:
        if not path.exists():
            mismatches.append(f"{_git_relative_path(path)}: path does not exist")
            if len(mismatches) >= 10:
                break
            continue

        stat_result = path.stat()
        issues: list[str] = []

        if stat_result.st_uid != current_uid:
            issues.append(f"uid {stat_result.st_uid} != expected {current_uid}")
        if stat_result.st_gid != current_gid:
            issues.append(f"gid {stat_result.st_gid} != expected {current_gid}")

        if path.is_dir():
            if not os.access(path, os.W_OK | os.X_OK):
                issues.append("directory is not writable/executable by current user")
        else:
            if not os.access(path, os.R_OK):
                issues.append("file is not readable by current user")
            if not os.access(path.parent, os.W_OK | os.X_OK):
                issues.append("parent directory is not writable/executable by current user")

        if issues:
            try:
                display_path = path.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                display_path = str(path)
            mismatches.append(f"{display_path}: {', '.join(issues)}")

        if len(mismatches) >= 10:
            break

    if mismatches:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr="\n".join(mismatches),
            details="Ownership or write-access mismatches detected in workspace",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout="",
        stderr="",
        details=f"Verified ownership and write access for {len(paths_to_check)} workspace paths",
    )


def _choose_git_roundtrip_file() -> tuple[Path | None, str]:
    """Choose a clean tracked Python file for a safe Git modify/restore roundtrip."""
    tracked_files, git_error = _git_tracked_files()
    if git_error:
        return None, git_error

    preferred_candidates = [
        PROJECT_ROOT / "tests/devcontainer/run_devcontainer_tasks.py",
        PROJECT_ROOT / "tests/models/test_tools.py",
        PROJECT_ROOT / "src/models/instructions/prompt.py",
        PROJECT_ROOT / "src/benchmark/runner.py",
        PROJECT_ROOT / "src/benchmark/workspace.py",
    ]

    tracked_set = {path.resolve() for path in tracked_files}

    for candidate in preferred_candidates:
        if candidate.exists() and candidate.resolve() in tracked_set:
            is_clean, error = _git_file_is_clean(candidate)
            if error:
                return None, error
            if is_clean:
                return candidate, ""

    for candidate in tracked_files:
        if candidate.suffix != ".py" or not candidate.exists():
            continue

        is_clean, error = _git_file_is_clean(candidate)
        if error:
            return None, error
        if is_clean:
            return candidate, ""

    return None, "No clean tracked Python file available for Git roundtrip test"


def task_git_checkout_roundtrip() -> TaskResult:
    """Verify Git can modify and restore a tracked file inside the workspace."""
    task_name = "Task 8: git checkout restore roundtrip"

    target_file, selection_error = _choose_git_roundtrip_file()
    if target_file is None:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr=selection_error,
            details="Could not find a clean tracked file for Git roundtrip test",
        )

    relative_path = _git_relative_path(target_file)
    original_content = target_file.read_bytes()
    marker = f"\n# devcontainer_git_roundtrip_{uuid.uuid4().hex}\n".encode("utf-8")

    try:
        with target_file.open("ab") as file_handle:
            file_handle.write(marker)
    except OSError as exc:
        return TaskResult(
            name=task_name,
            success=False,
            stdout="",
            stderr=str(exc),
            details=f"Failed to append probe content to tracked file: {relative_path}",
        )

    status_result = _run_command(
        ["git", "status", "--porcelain", "--", relative_path],
        cwd=PROJECT_ROOT,
    )
    if status_result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=status_result.stdout,
            stderr=status_result.stderr,
            details=f"git status failed for modified file: {relative_path}",
        )

    if not status_result.stdout.strip():
        return TaskResult(
            name=task_name,
            success=False,
            stdout=status_result.stdout,
            stderr=status_result.stderr,
            details=f"Git did not detect the temporary modification for {relative_path}",
        )

    checkout_result = _run_command(
        ["git", "checkout", "--", relative_path],
        cwd=PROJECT_ROOT,
    )
    if checkout_result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=checkout_result.stdout,
            stderr=checkout_result.stderr,
            details=f"git checkout failed while restoring tracked file: {relative_path}",
        )

    restored_content = target_file.read_bytes()
    if restored_content != original_content:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=checkout_result.stdout,
            stderr=checkout_result.stderr,
            details=f"File content did not match original after git checkout: {relative_path}",
        )

    final_status_result = _run_command(
        ["git", "status", "--porcelain", "--", relative_path],
        cwd=PROJECT_ROOT,
    )
    if final_status_result.returncode != 0:
        return TaskResult(
            name=task_name,
            success=False,
            stdout=final_status_result.stdout,
            stderr=final_status_result.stderr,
            details=f"git status failed after restore for {relative_path}",
        )

    if final_status_result.stdout.strip():
        return TaskResult(
            name=task_name,
            success=False,
            stdout=final_status_result.stdout,
            stderr=final_status_result.stderr,
            details=f"File still appears modified after git checkout: {relative_path}",
        )

    return TaskResult(
        name=task_name,
        success=True,
        stdout=checkout_result.stdout,
        stderr=checkout_result.stderr,
        details=f"Successfully modified and restored tracked file via git checkout: {relative_path}",
    )


def _require_vscode_user() -> tuple[bool, str]:
    """Check that the current user is the expected devcontainer user."""
    current_user = getpass.getuser()
    if current_user != "vscode":
        return False, f"This script must run as 'vscode'. Current user: '{current_user}'"
    return True, "User check passed (running as 'vscode')."


def _print_result(result: TaskResult) -> None:
    status = "PASS" if result.success else "FAIL"
    print(f"[{status}] {result.name}: {result.details}")
    if not result.success:
        print("--- stdout ---")
        print(result.stdout.rstrip() or "<empty>")
        print("--- stderr ---")
        print(result.stderr.rstrip() or "<empty>")


def main() -> int:
    """Run all devcontainer tasks and return process exit code."""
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
        task_import_requirements,
        task_workspace_ownership,
        task_git_checkout_roundtrip,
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
